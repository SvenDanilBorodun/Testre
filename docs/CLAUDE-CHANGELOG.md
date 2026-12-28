# CLAUDE-CHANGELOG — historical release narratives

This is the archived changelog that used to live at the top of `Testre/CLAUDE.md` (extracted 2026-07-02, at v2.12.1). It preserves the dated "Recent changes" narratives verbatim, newest-first. **Read it as history, not as current truth** — several sections are explicitly superseded by later ones (the GHCR section retires the offline-installer sections; P4 of 2026-06-28 retired the YOLOX/colour perception stack described in the redesign section), and every still-true invariant has been distilled into the rewritten `CLAUDE.md`. When this file and `CLAUDE.md` disagree, `CLAUDE.md` (and above it, the code) wins.

For future sessions: do not stack new dated release narratives into `CLAUDE.md` — fold durable invariants into its sections and add the dated story here.

## Dated stories (post-rewrite, newest-first)

### 2026-12-28, release 2.41.18 (`release/2.41`): what it is

**What 2.41.18 is:** 2.41.17 plus four repairs against lost work, and nothing else: the question about deleting all data belongs to the uninstall (below, 2026-12-27), and in Roboter Studio an import, another program or another tab no longer costs a pupil the open program (next entry). All four faults are old and in the version schools use; they were found on 2026-12-27 and 28 by an uninstall on a real Windows and by a review of an ordinary Studio lesson. 2.41.17 was tagged and is offered to nobody: offering it would have put the deletion question on every school PC once more. The hardware test runs once, on this build; what it asks of the real arms in Roboter Studio is unchanged since 2.41.17.

### 2026-12-28, release 2.41.18: a pupil's unsaved program is not lost without a word

- **What a pupil met.** „Importieren“ put the file straight onto the canvas: one with an unknown block left half of itself there, any other `.json` emptied it and said „Workflow importiert.“; Ctrl+Z was dead until the page was loaded again, and the autosave held the damage. „Neu“, „Öffnen“ (own program and template), the gallery and the version list replaced an unsaved program without a question. A saved program that was changed came back from another tab as the cloud had it, marked „Gespeichert“; the same for an import and for Python and Java.
- **What.** A file is tried on a workspace nobody sees; one that fails changes nothing, and the sentence says what is wrong with it. All six ways ask when the open program is not saved, before anything is cloned or restored in the cloud. Ctrl+Z cannot replace the question, because a load records no undo step for the Ziele. Unsaved work is there again after another tab, in its own row, still not saved; it belongs to one pupil and ends with the sign-out. A save on its way is awaited, so a new program does not get a second row.
- **The draft knows whether it was saved.** The question would have been wrong every morning: a saved program came back from the browser's draft as „Nicht gespeichert“ whenever the window had been closed. The draft now carries that mark and the time of the save, renewed at once with every save; a draft from an older version, which has no mark, counts as not saved. The draft still does not know its row: „Speichern“ makes a new „Neuer Workflow“ of it, as before (repaired on `main`).
- **Proven** on the real page and in Chromium with the production build: 67 points right, 34 of them wrong in 2.41.17. Cloud and robot link were stand-ins.

### 2026-12-27, release 2.41.18: an uninstall deletes the data only after a „Ja“ at the uninstall

- **What a teacher met.** Every install and every update asked „Sollen auch alle EduBotics-Daten des Windows-Kontos … gelöscht werden?“, in the middle of installing. „Nein“ was preselected. After a „Ja“ nothing seemed to happen, but a later uninstall deleted that account's datasets, models and calibration without a question. The uninstall itself never asked, whatever had been answered.
- **Why.** Inno Setup judges the `Check:` of an `[UninstallRun]` entry while installing, not while uninstalling: a „Ja“ writes the entry into the PC's uninstall log, a „Nein“ leaves it out, and the log keeps no question. The question came on 2026-06-07 (2.7.0) in the belief that it is asked at the uninstall.
- **Older installations, whatever they answered.** An update appends to that log. Up to 2.6.1 every install wrote `wsl.exe --unregister EduBotics` into it, without a question. A PC set up with such a version and updated since loses its data at an uninstall even if every question was answered „Nein“.
- **What.** The uninstaller asks in its own code, once, after „wirklich entfernen?“ and before any file goes, with the text it had and „Nein“ preselected. „Ja“ stops the containers and runs the same guarded script as before; a silent uninstall asks nothing and deletes nothing. No install and no update asks any more.
- **After a „Ja“ that deleted nothing, the uninstaller says so.** The account at the UAC prompt is often not the one that used EduBotics; a „Ja“ then found no environment, and the last window said only that EduBotics was removed. One box now says that nothing was deleted, how the other account deletes its own data (`wsl --unregister EduBotics`, no administrator rights needed), and where the log is. It comes too when WSL does not answer, the removal fails or the disk is not provably the account's. The question says „die EduBotics-Daten“ and no longer „alle“: the program's settings in the account stay.
- **What stands in the logs already does no harm.** All three kinds of old entry (up to 2.6.1; 2.7.0 to 2.41.4; 2.41.5 to 2.41.17) carry the RunOnceId `UnregisterDistro`, and of the entries with one RunOnceId the uninstaller runs only the newest. The new version writes one that does nothing. It has to stay in every later version.
- **One log for the PC, whoever installs.** The log belongs to the program and its folder, not to a Windows account, and AppId, folder and rights are the same in every tagged 2.x version. An update into another folder (only `/DIR=` does that) gets a log of its own, and Windows' list of programs then starts the new uninstaller.
- **Proven on GitHub's Windows** (Windows Server 2025, runs 52181796301, 52183969343 and 52185001878) with the real `robotis_ai_setup.iss` of 2.6.1, 2.41.4, 2.41.17 and this version, built with the release's Inno Setup 6.7.0 and clicked through in their own windows. The root file system, the program and what Setup runs while installing were stand-ins.
  - A stand-in at the place of `wsl.exe`, 29 ways through install, update, two updates and uninstall. Two show the fault as it is in the schools (data gone with „Ja“ at the install, and with „Nein“ over a 2.6.1). In the other 27 this version never asked while installing; every uninstall with a window asked once, a silent one never; „Nein“ and silent kept the data over each kind of old entry, over three versions in a row, over an installation by another administrator and in another folder; „Ja“ removed it, once, after the containers. The box came in the three where a „Ja“ left the data (a disk that is not the account's, an account without an environment), and in no other.
  - A real WSL2 distro named `EduBotics` (WSL 3.0.5, the real uninstall scripts under Windows PowerShell 5.1), over a 2.41.17 with „Ja“: after „Nein“ a file in it is there, and still there after a new installation; after „Ja“ the distro is gone. The guard read the real registration and the disk's owner (the account itself).
  - The command of the box, typed by a real account without administrator rights: its own distro and disk are gone, the administrator's data is there. With its registration turned to the administrator's disk in the old shared folder, WSL reported success and the disk stayed (the trial did not list the distros afterwards). Not measured: the same from an elevated prompt (`docs/KNOWN-ISSUES.md`).
- **What it cannot reach:** a PC that is uninstalled before it was updated runs its old entry.

### 2026-12-27, release 2.41.17 (`release/2.41`): what it is

**What 2.41.17 is:** 2.41.16 plus what failed in an ordinary Roboter Studio lesson around an exact arm, found by a review that played whole programs from the picture to the cube in the claw. Owner: „Yes, repair first“ (before the tower kits are used), and for the last one „Yes, repair it too“. 2.41.16 was tagged and is offered to nobody; the hardware test runs once, on this build. Played in simulation, on both arms, in blocks, Python and Java; no real arm has seen it.

- **„Arm aus dem Bild fahren“, a command for the student.** At the Grundstellung the arm stands before 18 % (V1) and 23 % (OMX) of the printed zone; a cube there is not seen. The first repair drove the arm out of the picture by itself and made it swing without end in the usual endless program. Owner: „Don't make it automatic. I want it to be able to implement as a function in Blocky, Python and Java. So it's something the students can build into the program." So it is a choice on the block „Heimposition“, offered ready-made under its own name, `robot.clear_view()` and `Robot.clearView()`. Without it no program moves the arm where 2.41.16 did not; the waiting sentence of „Greife“ says that the arm may hide the cube and names the command. A choice and not a new kind of block, because a page of 2.41.12 or 2.41.16 stops loading at a block it does not know, says nothing, and a save there writes the rest over the program; the choice they ignore, open the whole program and drive to the Grundstellung. With the command 0 of 144 cubes missed on each arm (before 34 and 20).
- **From there every next step works on a V1 without an arm check too.** A program that started there had 23 of 40 „Greife“ refused at the camera tower, now 3 of 40, as from the Grundstellung. The guard and its limits are unchanged; the ways go over the Grundstellung, and a start within 0.05 rad of that pose is judged from the pose (`motion.start_pose`).
- **A cube with a neighbour** is gripped from its free side. Whole programs with two cubes side by side, both taken, of 120: OMX 55 → 101 (with an arm check 61 → 110), V1 63 → 109.
- **The robot goes for a cube only when it lies still, and to where it lies:** not while a hand holds, pushes or turns it. 165 of 175 programs in which a hand brought the cube ended with an error; now all take it.
- **Two cubes with one number** (a sheet printed twice): 26 → 39 of 40 on the OMX, 27 → 39 on the V1.
- **An event block that moves the arm beside a main program that moves** made the arm jump by up to 1.6 rad: the main program planned from where the arm had stood before it waited for it. As old as event blocks. Every moving command reads, plans and drives under one hold of the lock now.
- **The page says before „In der Cloud starten“** where the arm has to stand: as at the beginning of the recordings.

### 2026-12-25, release 2.41.16 (`release/2.41`): what it is

**What 2.41.16 is:** 2.41.15 plus eight repairs, each built and checked by itself on a branch of its own, then merged here (their stories below): what a dead split left and whose the private takes are; an image load that is judged by the bytes that come, on the Orange Pi and in the Windows program; datasets that go up and down over a slow school line; an arm check that cannot be read for a moment; messages that still appear after a page was left, boxes that go again, and one box for one notice of the robot; and true sentences about the leader's supply, a fall whose direction nobody knows and a way past the camera tower that cannot be judged. 2.41.15 was tagged and is offered to nobody, so the hardware test with the tower kit is 2.41.16's, one test and not three. The tower's contract, the kit, the mats and the guard's distances are 2.41.14's. The four version sites read 2.41.16. The tag and W6 are not part of it.

### 2026-12-25, release 2.41.16: messages after a page was left

- **What a student saw, since 2.41.12.** Whoever had left Aufnahme, Training, Inferenz, Daten or Roboter Studio once got no message any more, on any page: no „gespeichert“, no error, no notice of the robot. A box that stood there at that moment stayed, over the buttons under it. Loading the page anew ended it, until the next such page was left.
- **Why.** `react-hot-toast` 2.6.1, in the lock since the grouped update of 2026-12-11. When one listener of its store ends, its built file takes the FIRST one off the list and not its own (`findIndex(([l])=>l===t)` compares the toaster's name, which all share; the source in the same package has it right). Those five pages listen for their limit of three boxes; the first in the list is the app's own `<Toaster>`.
- **What.** The version is fixed at exactly 2.5.2, the one of 2.41.9, without `^`: the range allowed 2.6.1, and nothing newer exists. Nothing else in the lock changed.
- **Why no test saw it.** With 2.6.1 installed on purpose the whole page suite is green but for the new file: every other test looks at one page, or puts a stand-in in the library's place. `src/__tests__/messagesAfterLeaving.test.jsx` leaves each of the five pages for every other one, in the whole app, and asks for a message of the robot and one of the page, once each, gone after their time: 32 of 32 red with 2.6.1. A grouped update that brings 2.6.x back is red there.
- **The teachers' page never had it.** It listens nowhere but in its `<Toaster>`, which never ends.

### 2026-12-25, release 2.41.16: one notice of the robot is one box

- **What a student saw.** In Roboter Studio every notice of the robot stood there twice.
- **Why.** `useRosTopicSubscription` subscribed the robot's own topics (`/task/status`, `/heartbeat`, `/training/status`, `/huggingface/status`) in every instance. StudentApp holds one for all pages; Roboter Studio has held a second one since its first version (2026-05-05), for the status and the sensors of a program. No other page does.
- **What else happened twice**, measured with the whole app over a stand-in for the robot link: an upload that ended while Roboter Studio was open was registered with the cloud twice; Roboter Studio opened during a recording said „Aufnahme gestartet!“ again; and going in or out set the link to „disconnected“ until the next heartbeat.
- **What it is now.** One listener. Roboter Studio's instance passes `robotTopics: false` and has the program's topics alone. No filter on the text and none on the time: the robot may say the same thing twice, and then it counts twice. The same code as on `main` (6dd586853), where the robot has no `/training/status` any more.
- **Fence.** `src/__tests__/oneRobotListener.test.jsx` mounts the whole app and counts boxes and listeners on every page, over a restart of the robot, with no link at the start, and on leaving and coming back. `messagesAfterLeaving.test.jsx` expected two boxes in Roboter Studio until this commit.

### 2026-12-25, release 2.41.16: a box taken away under the mouse no longer keeps all others

- **What a student saw.** Boxes that never go, over the buttons under them, until the mouse went onto a box and off it again or the page was loaded anew.
- **Why.** `react-hot-toast` stops the time of all boxes while the mouse is on one, and goes on when the browser reports that the mouse left. A box that is taken away under the mouse reports nothing. 2.5.2 and 2.6.1 alike.
- **Measured in Chromium with the real page:** „Rückgängig“ clicked in a box, and every later box stays (here and on `main`); the limit of three does it too when nothing follows under the mouse (`main`, the same code).
- **What.** `components/ToastPause.jsx` beside the app's `<Toaster>`, for every page and every way a box is taken away: while the time stands still nothing runs out, so a box that goes was taken away, and the library is told that the mouse left. The same code as on `main` (3745217da); the class `su-toaster` on the boxes' container came there with the version (cd41cd59a) and comes here with this.
- **What it costs.** When a box is taken away while the mouse is on another one, that other one's time goes on too: it can run out while it is being read.

### 2026-12-25, release 2.41.16: a direction nobody knows is not named

- **Why.** „Stoppen“ on a V1 under the tower asks when the driver says `back`, and also when it says nothing (`unknown`: no reading, no message within the bound, a WSL that fails). Both times it said „Aus dieser Lage würde er nach hinten zum Kameraturm fallen“ and showed that fall. A student who believes it holds the arm on that side, and it may fall forward.
- **What.** `back` says what it said. `unknown` says „Beim Stoppen wird der Arm weich und fällt. Wohin, weiß EduBotics gerade nicht. Halte ihn beim Stoppen fest, keine Hand darunter.“, without the picture: on the Orange Pi's System tab and in the Windows program, there for „Stoppen“, „Arme scannen“ and the window's close button alike. When it asks, the title, the two buttons and what a stop does are as before.
- **The Startseite made the same claim.** „Der Arm liegt so, dass er beim Aktivieren dem Kameraturm zu nahe käme“ stood there also when the driver could not judge the way (`unjudgeable`: no reading of the arm, or one that cannot be right). It says now that this cannot be checked, what to look at, and to start the environment again: „Prüfe, ob sein USB-Kabel steckt und sein Netzteil an ist, und starte dann die Umgebung neu. Hilft das nicht, lockere ihn, …“. Neither reason is shown from „Arm lockern“ until the arm is locked again: nobody who holds it, or is about to, is sent to the cables. When an activation is held back or refused is as before.
- **On the page the robot's word is live.** Pressed before the first word has come, the question follows it: to the tower's sentence and picture on `back`, to „fällt nach vorne“ on `forward`. It still only asks. The Windows program reads once, before it asks. The sentences at „Stoppen“ are the native app's (`main`).
- **Not the native app's: what to do without a reading.** Its driver finds the arm again when the cable is back. This one opens the port once, when it starts. Measured with the real driver over simulated servos: after a pulled cable that is back in, the state stays `unjudgeable` and „Arm lockern“ is refused, until a new start; after a break of the 12 V the readings come back by themselves. With the native app's sentence both remedies led nowhere. Laying the arm forward stays the second one: a joint outside its window is `unjudgeable` too, and there a new start does not help.

### 2026-12-25, release 2.41.16: the leader of an OMX has no power supply

- **Why.** After a scan that found no arm, the Orange Pi's page asked to switch both arms of an OMX on with the „12-V-Netzteil“. The kit holds one supply, and it is the follower's: ROBOTIS, „No Power Supply Required for Leader (OMX-L)“, it „works with just a single USB-C connection“ (ai.robotis.com/omx/introduction_omx.html). The leader's XL330 motors take 6.0 V at most. A sentence that lets a student look for a supply at the leader sends them there with 12 V.
- **What.** Every sentence that did so: the Pi's page („… das 12-V-Netzteil des Follower-Arms einschalten. Der Leader-Arm bekommt seinen Strom über USB: Nie ein Netzteil an ihn anschließen.“), the recording page and the recorder for a leader that sends nothing (they name its USB cable), the recorder's „Ist der Leader-Arm eingeschaltet?“ („verbunden“ now, as the button „Leader verbinden“), the Windows program and the Pi's agent when a scan finds nothing (the follower's supply, „der Leader-Arm braucht keines“). `docs/TURM-KIT-AUFBAU.md` says it where the leader's place is described.
- **Read with the same fact and left:** the sentences for a V1 and for a robot of one arm (their 12 V are right), the driver's and the start script's (V1 only), the activation's (it names the leader's USB cable already), the kit guide's safety part and with it the poster („Das 12-V-Netzteil des Arms“ is the arm that moves), the setup wizard („per USB anschließen“). `main` has the same sentences and a fence for them.

### 2026-12-25, release 2.41.16: a file that cannot be opened for a moment is no answer

- **The measured arm became the nominal one.** The arm model reads `arm_check.json` once after each write. The store took every file it could not open for one that is not there, so when that one read got no file handle or met a bad block, the arm was the nominal one until the next write: 5.1 mm beside the measured one in the simulation that found it; with the joint errors of the tests here 2 mm (OMX) and 10 mm (V1). The tower guard, whose own read had come through, kept the distance that is signed for a measured arm (14.5 mm, OMX 11.5) instead of 29.0 and 23.5.
- **Now the store remembers** what it last read or wrote and answers with that while a file gives no answer; a file that is not there, and one that holds no JSON, are answers as before. No list of reasons decides it: every error of the system but „no file lies there“ is no answer, for a damaged card has numbers of its own (the check of this repair). A node that knows nothing yet says „none“ and everybody asks again with the first read that comes through. One lock is held for a read or a replacement, or a read that began before a write could bring the old arm check back from memory. A lens of the Kamera-Tafel that is used up is forgotten too.
- **A finished arm check was told as stopped** when the record of an earlier skip beside it could not be deleted. It was written and in force. `discard_camera_only` raises for nothing any more: the arm check comes first in every read.
- **What can cause it on a school's robot:** the node has no file handle left (cameras, ROS and datasets share one limit), no memory for the open, or the disk answers with an error: the Pi's microSD, or the PC's disk below the WSL. No other program can be in the way as on Windows. No school has reported it, and nobody has seen it on a robot; it was found while the native app's store was built on `main`, and reproduced here with a failed `open`.

### 2026-12-25, release 2.41.16: a slow school line is not a dead one

A dataset could never be loaded over a slow line, and a longer video never went up. Found by a check of the native recorder on `main`; this release's code did the same to the megabyte.

**The way down.** `huggingface_hub` writes a file in pieces of 10 MB and loads eight files at once. The supervisor of the download saw only the disk and ended the worker after 120 s without growth. At 2 Mbit/s, sixteen videos of 4 MB: 30.4 MB had come, 0.2 MB were counted, „kommt nicht mehr voran. Prüfe die Internetverbindung“, everything removed, the next try the same. A Start that has to load a newer online version was refused for the same reason.

Two ways were judged on the product's own service, worker and client behind a line of a real speed:

| Line | The library's piece made small (256 KB) | The bytes that came are counted | As built: both, 64 KB, and what is below |
|---|---|---|---|
| 2 Mbit/s | loads (the check's run) | loads | loads, 281 s for 64 MB |
| a classroom of 15 behind 1 Mbit/s | „stalled“ after 177 s: eight pieces together need 250 s | loads | loads |
| the same over TLS | „not reachable“ after 150 s with both: a TLS record needs longer than the ten seconds the library waits | | loads |
| 2 Mbit/s, every connection cut after 30 s, videos of 12 MB | — | „not reachable“ after 189 s: 46 MB came, no piece was ever whole | loads, 529 s for 96 MB |
| 2/15 Mbit/s, cut after 60 s | „not reachable“ after 371 s, with the count as well | — | loads, 420 s for 4 MB |
| 2 Mbit/s, every connection reset after 45 s | before: the first reset is the end (93 s) | | loads, 293 s: 2 MB more than the dataset |
| 2 Mbit/s, the line gone for 20 s | before: „not reachable“ at once, all lost | | loads after 40 s as well, for 14 MB more |
| dead: connections open, no byte | „stalled“ | „stalled“ | „stalled“ after 122 s, as before |

- **The count is the lasting half.** httpx counts an answer's bytes while they come, a documented property made for this; the worker tells it every half second and the watch wants growth. It holds at any speed, and a library that changes its pieces changes nothing.
- **The piece is what a cut costs.** It is a constant of the library, no setting: a version that does not read it loads as before, and a test is red (in the image, which takes the newest library, the Daten smoke too: run in the shipped image, `huggingface_hub` 1.33.0, httpx 0.27.2, hf_xet 1.8.2). A line of 5 Gbit/s needs 0.8 s of CPU for 512 MB instead of 0.6; an ext4 disk gets the same number of writes (191 of 210 MB), so an SD card feels nothing.
- **The library's own end.** It asks for the rest of a file after a connection that was closed, never after one that was reset, as a lost network can do to all of them at once. The worker lets a reset end like a close. And a connection that cannot be opened ends the whole download, whatever is there: `_fetch` tries on while tries bring files, ten times without one.
- **What a next download can use.** Within one download everything whole, and of a file under way all but the last piece. Once the worker is ended nothing is kept, on purpose: a folder that is half a dataset beside the student's own would need rules of its own (whose it is, how old, when it goes), and what used to end a working download is gone.
- **The watch counted every change**, so a file the library gave up, which it removes, bought a dead line another 120 s. Only growth counts now.

**The way up, the same class.** hf_xet sends up to 64 MB in one request and ends it after 300 s, however well it goes. A video of 12 MB at a classroom's share of 2 Mbit/s: five requests of 5 MB each, 27.8 MB sent, and after 1,821 s „Das Hochladen kommt nicht mehr voran“. Every video longer than about 12 s, every time. And the worker's own watch heard of a file when it was whole. Now hf_xet's own count reaches the watch, and a request has five hours: the same video goes up in 794 s, in one request. A line that is dead is found after 30 min, as before.

**Progress has to be worth something** (the check of this repair, the same day). The first watch took any byte for progress. A line that brought one byte every 100 s was „loading“ after 50 minutes with 760 bytes, and behind a proxy that answers „the rest, please“ with the whole file a line that is cut went round for good; before, both had ended within two minutes. Now the count is how far each file has come, and a line below 512 bytes a second over the 120 s is dead, up as well over its own times. Of 15 pupils with eight connections each behind one line of 1 Mbit/s (Linux TCP, one router queue, delays of 10 to 150 ms) the one with the least got 1,738 bytes a second in his worst 15 seconds. After 486 cuts of one file Python's recursion limit had ended it, because the library asks for the rest by calling itself: the worker has more room now. And the five hours of an upload's request had held for downloads of the same process too.

**Against the real Hugging Face** (a public dataset, no token, a proxy that slows the line to 2 Mbit/s and cuts every connection after 12 s): counted 7.7 of 7.9 MB, continued at byte 2,031,616 and 4,718,592, whole after 37 s.

### 2026-12-25, release 2.41.16: an image pull is judged by its bytes

`docker pull` without a terminal says nothing while a layer comes, and the server image is one layer of 1.6 GB (1.25 GB on the Pi). The Windows program ended a pull after 120 s without a new line, the Pi's agent after 600 s in all, so below about 106 and 17 Mbit/s the image never came, and Docker 27.5.1 keeps nothing of an ended pull. `image_pull.py`, one file in both programs, asks the engine itself over `docker system dial-stdio`: a pull ends after 600 s below 512 bytes a second, says what has come and how long the rest takes, asks for the room on the disk before it loads, and has succeeded only when the image is here with the registry's digest. A load that was cut off is taken up at the Pi's next start: until now only a tag that had just changed asked for it. On a card without room the versions before are freed, which nobody can start any more, and that load is tried once more; until now such a Pi had no robot until somebody came with a terminal. Images are never freed while the `.env` names another version.

### 2026-12-25, release 2.41.16: an unfinished build says that it is one

The rescue of the day before („the only place of a take is no litter“) reached too far: also into builds of the new version itself.

- **How:** a split builds for minutes. When its worker died there (no memory, the time limit) and the robot ran on, the student could delete one of the takes that were being moved. The next start found the build, saw a take that no dataset had, and brought the new dataset back, with the take he had deleted and one that stood in the old dataset as well: at 24 of 47 moments. 2.41.15 did not.
- **Now** our own build says beside it that it is unfinished, until the split's journal is on the disk. Until then no name has moved and every take stands where it comes from, so the build is litter. The rescue stays for what an older release left.
- **The walk of every dead edit asks two more questions** (`test_an_edit_that_died.py`): did a take he deleted come back, and does one stand twice? It found two more at once: a dataset that is deleted while the note of its dead split could not be read (the hidden backup came back under its name), so a delete settles first like every edit; and the same on `main` in Windows' layout.
- **The start's sentence** says that takes may also stand in another dataset.

### 2026-12-25, release 2.41.16: the record names the private takes

„Never goes public“ was not true yet. The check of the day before found nine ways of 21 that ended with a private lesson in a public repository, and our own advice led into the first:

- **How:** a lesson with „Privat“ onto a public dataset, recorded while Hugging Face did not answer, was held back at the end, rightly, with the sentence „wähle „Öffentlich“ oder gib der Aufgabe einen anderen Namen“. Whoever did the first published the lesson that had been held back. The same through „Ersetzen und hochladen“, „Beide behalten“, and with the upload switched off. 2.41.15 ends 17 of the 21 so.
- **Why:** the record said one yes or no for the whole dataset. That cannot tell „private takes are only here“ from „made public on purpose“.
- **Now** it names the takes. The one upload of every path puts nothing into a public repository while one of them is only here. The student reads which ones, where he is, and has two ways: „Aufteilen“ puts them into a dataset of their own, or he ticks „Auch die privaten Aufnahmen veröffentlichen“, which holds for exactly what he was shown.
- **Written before the first frame,** not after the lesson. A hard end in between left a private take without a word (12 of 63 moments), and a full disk only a line in the log. Now a Start that cannot write it does not record. That also took out the notes at the checkpoint and at the end, and the waiting for a held record.
- **A damaged record** counted as „all private“ when it was uploaded as it was, but the next Start, edit or note wrote a new one that named no older private take, and they went out with the next split or deletion. Whoever writes a record starts from `record_that_counts` now. Never seen in a school: the file is flushed and replaced in one step.
- **The 28 ways run in the image** (`docker-publish.yml::smoke-test`), with the shipped package and the image's LeRobot; in `ci.yml` they skip, there is none.
- **First whether Hugging Face has another version, then whether it may see the private takes.** The other way round an older copy that was restored heard of private takes that „are only here“, though they were online; the page has to ask which version stays.
- **Two things found on the way:** „Aufteilen“ leaves at least one episode where it is, so when every take is private the sentence names the repository's settings instead. And an old upload that landed without a confirmation takes the numbers out at the next Start.

### 2026-12-25, release 2.41.16: the only place of a take is no litter

„After one dead edit none is lost“ was not true. The check of the work before this found the case: a split dies before its last rename, the student splits again under another name, and that goes well. The second split takes the first one's note, and the start threw the build of the moved episodes away as litter. The second edit need not die at all.

- **Now** a whole build whose name nobody has gets the name when it holds a take that is nowhere else, looked for in every dataset beside it and in the backups. The start asks for these last, when everybody else is settled.
- **The first cure rescued too much.** It also gave a name to the build of a merge that had died: 57 of 652 states with takes twice instead of 17. A merge never touches its sources, so what is missing there the student has deleted since. Such a build is known by a whole dataset in it that still stands. Now 23. The six more are splits that died while they were still building, and then the student deleted some of the takes himself: the disk looks the same as in the case above, to the last folder, so they are kept.
- **What comes back is said.** A dataset he had never seen, or one with episodes he had deleted, stood there without a word. The start names it now.
- **Whose it was** nobody knows, so it is private when a dataset beside it is.
- **A backup gets no name when everything of it stands** in the dataset: the student had loaded the online version, and got a needless second copy.
- **Three things no test had held:** that all of the takes means all in the real engine, that a backup which is put back keeps its own record, and that half a download beside an old backup says nothing about it.

### 2026-12-25, release 2.41.16: the page alone makes nothing public

The check of the work before this found it: in every release since 2.41.9 a dataset recorded as private could go public without a word.

- **How:** the upload dialog asks the robot who would see the dataset. When that question itself failed (the robot's service busy or gone, a time limit), the dialog showed no line about it, offered „Hochladen“ all the same and sent „public“, and the robot made what it was told.
- **Now** the one upload every path goes through takes „private“ when the record or the page says so, and asks once more when the record does not know but names its origins. No answer about an origin is no „public“ either: before, the first one that stayed silent ended the question with „public“, also when the next one was private. Nothing is created then.
- **The dialog** offers no upload after a failed question, only „Erneut versuchen“. When Hugging Face could not be asked it says so; the upload then asks itself.
- **Looked at,** where a page's word alone decides about public: the upload of Daten, an older page's, the end of a recording and „Beide behalten“ all end in that one upload. The Aufnahme form decides for a new dataset, as it should.

### 2026-12-25, release 2.41.16: what was chosen as private never goes public

Somebody records with „Privat“ onto a dataset that began as public: the record kept the first choice. Looking at it found two more, and the second was the worst.

- **The other way round:** the first lessons were recorded with „Privat“ and were not online yet, then one more with the form's default „Öffentlich“. The upload made a public repository of all of them.
- **„Privat“ onto a dataset that was public online:** the lesson went public, and the finish card said „Privat gespeichert als“.
- **Now** the strictest known choice holds as long as nothing is online, and „Privat“ onto a public one is refused at the Start. Nobody waits for the question longer than five seconds, and only who chose „Privat“ is asked for at all. Without an answer it records, and the upload, which knows for certain, sends nothing and says the same sentence.
- **The form took the recorder's decision for the student's.** It copies the running session's visibility, so one dataset kept private would have made the next task private as well, which the cloud cannot train. It leaves the choice alone now in a session it started itself. „Hochladen“ had the same fault once.
- **The finish card says what happened,** by the repository's own word, and why a dataset stays private although „Öffentlich“ was chosen.
- **Not built:** a form that knows before the Start (`docs/KNOWN-ISSUES.md`).

### 2026-12-25, release 2.41.16: as private as what it is made of

Rescued datasets had been given their „private“ back, and the next question was what a merge does. It took the first dataset's word: public first and private second was offered to everybody.

- **The rule:** what is made of a dataset is suggested exactly as that dataset would be. One source known to be private makes the merge private. The first idea, „unknown is private“, was taken back the same day: the upload dialog has no switch, a private dataset cannot be trained in the cloud, and the owner decided twice that public is the default for that reason (`D-20261005-aufnahme-public-default`, `D-20261215-keep-public-default`). The rescue of 2026-12-24 had that idea too, and a crash would have left a dataset nobody can train. Unknown stays unknown now, everywhere.
- **Why anything was unknown:** a download asked Hugging Face for the visibility and did not write it down, in every release since 2.35.0, unless it was a copy under a new name. It does now, and „Beide behalten“ as well.
- **The old ones,** really private ones among them: the dataset itself was never at risk, its repository keeps its visibility. What was made of it was. The record names the origins now, and the dialog, which asks Hugging Face anyway, asks for them too. One that is gone, not allowed or not answered changes nothing.
- **Looked at:** merge, split, the rescued backup, a copy under a new name, a download, „Beide behalten“, and the edits in place (delete, repair), which keep the record as it is. There is no import and no other copy.
- **The dialog says what „privat“ costs,** in the Training page's own words.

### 2026-12-24, release 2.41.16: a merge takes a take once

After a dead split the whole backup can become a dataset beside the one that went on, and a merge of the two trained some takes twice. The same happens without any fault: A and B merged, and the result merged with A.

- **Now** a take that several of the chosen datasets have, rows, pictures and task text the same to the bit, is in the result once, and the message says how many there were. The first dataset keeps its takes and their order. One that a dataset has twice itself is the student's own and stays twice, as in „Beide behalten“.
- **Never on a likeness.** The same pictures encoded anew are another take, and so is the same take with another text in a single frame: the text is trained on. „Beide behalten“ judges by rows and pictures alone and keeps this side's text, as before.
- **Every chosen dataset is judged first** (robot, cameras, window, record rule), also one of which every take is a double: it gives the engine nothing to look at, and the first version let one of another camera window through.
- **The room** is counted for what is written, in the edit worker, which alone knows the doubles. Before, the robot's node refused a merge for the sum of its datasets.
- **An older page** beside a newer robot shows its old sentence with the sum it counted itself; a newer page beside an older robot the same.

### 2026-12-24, release 2.41.16: the takes say whose they are

The check of the repair before this one found four ways in which a dead edit still cost takes at the update, not two, and three smaller faults. „Nothing on the disk says any more that they belong together“ was not so: the takes do.

- **Four ways.** Always another dataset stood under the name of the old one, or of the split's new one: two others merged under a name that was free for the moment, the rest merged with another under the new name, a new one recorded after the old one was deleted. The recovery went by names. Now it compares the takes, by the identity „Beide behalten“ has: the rows, and the pictures where the rows agree. It survives a deletion, a split, a merge and „Reparieren“, which copy; a re-encoded take is another one, and never decides that something goes.
- **Not taken from the check's own trial:** „a build that shares one take with the dataset was never moved“. A dataset may have a take twice, a split can part the two, and the build would have gone with the others in it. It goes when all of its takes stand in the dataset, and not while the split's rest stands there: then they had moved, and each may have an equal in the rest.
- **Measured** with the real 2.41.9, 2.41.12, 2.41.13 and 2.41.14 as makers, one or two killed edits and up to three more things done. The first three do the same with the same seed, so the 2,585 end states are 1,281 different ones: 2.41.15's rules lost takes in 9 of them, these in 3 (two dead edits), and none since the entry „the only place of a take is no litter“. A second start changes nothing.
- **A start that was cut off itself** gave the same episodes two names: at 12 of 250 steps over 14 states with 2.41.15's rules, at none of 253 now. The backup goes before the build gets its name, and the dataset under the new name is known by the files in the journal: without a record it was taken for the split's own.
- **Takes twice** became a dataset beside the one that still had them: when no name had moved yet and an episode was deleted since, and after a kill between two removals of an undo. Both are closed. What stays needs the whole backup.
- **Privacy.** A rescued `x_2` had no record, so the upload dialog offered a private dataset to everybody. It keeps „private“ now (what nobody knows: the entry of 2026-12-25). The dataset recorded under the old name had been given the old record, with files that were not its own: its upload was refused for good.
- **Smaller ones.** A name of 95 or 96 characters got one more and was on no page; a backup half removed came back as a card that does not open; a record newer than the journal was overwritten; two cards had one title; a damaged journal kept the episodes hidden at every start.

### 2026-12-24, release 2.41.15 (`release/2.41`): what it is

**What 2.41.15 is:** 2.41.14 plus the repair of edits that died, four commits, each with its tests, red and green on this branch (the two stories below): three ports from `main` (a028017f, 6d891acb, 1441065a) and the repair that 2.41.14's own check led to. 2.41.14 was tagged and is offered to nobody; the hardware test with the tower kit is 2.41.15's, one test and not two. The tower's contract, the kit, the mats and the guard's distances are 2.41.14's, so „ab Version 2.41.14“ stays in the guides; only three sentences that asked for exactly 2.41.14 say „oder neuer“ now. The four version sites read 2.41.15. The tag and W6 are not part of it.

### 2026-12-24, release 2.41.15: a dead split is never undone over what came since

- **A take recorded since went with the undo.** 2.41.13's edit worker dies while it splits a dataset, the robot runs on, the student records another take onto it, and the next start, of 2.41.14, puts the old backup back: that take is gone. Found by the check of the port to `main`, with the real 2.41.13 as the maker of the state. 2.41.14 itself settles a dead edit before anything else happens to its dataset, so only a worker that died in the last session before the update can leave such a state.
- **The whole class, measured.** 2.41.13's split, deletion and merge killed at every step that leaves something behind, then one to three things done with 2.41.13, then a start of the new release: 531 states. 2.41.14 lost something in 53 of them, now 2. Most were this fault. Others: a dataset recorded under the name that was free between an edit's two renames cost the old dataset everything; a download or a merge that took the new dataset's name cost the moved episodes. The two left need the worker dead between two renames, 0.1 ms apart on a Mac, and then the old dataset deleted or merged over under its own name; nothing on the disk says any more that they belong together.
- **How it is decided** (CLAUDE.md, „No recovery goes back …“): by the hashes in the split's own journal, not by names or times. A file that is missing is no sign of use: an undo that was cut off half way would else end with the backup removed. „Else forward“, as the check had proposed, would have dropped the backup: with the split's build swept away it is the only place of the moved episodes, and that cannot be told from „the student deleted the new dataset“. So it gets a name instead of being removed.
- **The upload refused such a dataset for good** as „changed on disk“, in 33 of the states with 2.41.14's own code: the record of the split's rest was left beside the restored original, or written over the newer one of an edit.
- **A name that is free only for the moment.** A deletion or „Beide behalten“ that died between its two renames leaves the dataset on no page, with its backup beside the empty place. A split or a merge into a new dataset of that name was allowed, by 2.41.14 as well, and the next start removed the backup for it: the old dataset, whole. The name counts as taken now, and the student reads the sentence there is for it (from `main`, 1441065a).

### 2026-12-24, release 2.41.15: when a backup is whole

- **A backup that lost only its stamp** counted as whole, for no table names the stamp. Undoing a split then put back a dataset of the tower without it: refused to its own robot, and open to every other (from `main`, a028017f). Every reader of the camera, the window and the record rule has a test now in which the stamp is silent exactly once.
- **A backup without its newest table** counted as whole too: a row for every take it counts is asked now. And a split is refused beside an older edit's backup that does not go, for undoing the split would put that one over the takes recorded since (both from `main`, 6d891acb).

### 2026-12-24, `release/2.41` on top of 2.41.14: whose pictures they are, and nothing old before the new is on the disk

- **Pictures of another take.** „Reparieren“ makes a torn table row again (the entry below), and it took a number of pictures for the proof of whose they are. The takes of a lesson are equally long. With twelve pictures lost in the first take of a lesson of 2.41.9 and twelve in its last, ninety pictures „were“ the first three takes: all three came back whole, each under the pictures of the next, and the gate agreed. The lesson behind a video that LeRobot had rolled into a second file got that file. **A third way needed no torn table**: a save that failed while a collision took the error stop leaves its pictures in the video, and LeRobot's own table gives every take behind it those of the take before; „Reparieren“ and the deletion of the hurt take kept them.
- **The proof is LeRobot's order now** (CLAUDE.md, „A take never comes back under another take's pictures“). x264 writes its name into the first packet of what it encodes („Write the SEI as part of the first frame“, libavcodec's libx264.c); LeRobot starts one encoder a take and joins by copying packets, so the name says where a take begins, and HEVC, AV1, Apple's hardware encoders, OpenH264 and MPEG-4 say nothing. Not taken: names only at the sums of the lengths (one take with lost pictures would cost the lesson), as many files of every kind as tables (a count again), times of files (a copy loses them, a Pi without a clock invents them), `stats.json` (the sum over all takes stays the same when two are exchanged).
- **Tried:** some 340 random lessons of 2.41.9's own recorder (lost pictures, full videos, failed saves, edits in between), damaged at random and repaired 1,825 times, every kept picture decoded and compared with its row: none wrong; before, the same walk found wrong ones. A lesson of 36 takes at LeRobot's real limit (196 and 39 MB a camera): 38 of 38 kept whichever tables are torn, where only the first file's 30 were; 7,600 pictures looked at.
- **Nothing old goes before the new is on the disk.** After an edit the names of the new files were on the disk within seconds and their content up to half a minute later (ext4), and the old copy was gone: 42 of 42 power cuts soon after „repariert“, a deletion or a split left nothing that loads. SQLite's order now: the content, the names, then the deletion. 480 simulated cuts during and after each kind of edit: none lost. The time is the disk's: 193 MB on a disk of 10 MB/s took 2 s until „done“ and 18 s behind the student's back, now 20 s; the page counts the files meanwhile.
- **An edit that was cut off is settled first.** A split's journal the boot could not read left half a dataset that looked like any other. A lesson on it was rolled away at the next boot without a word, and an edit cleared the backup with the moved episodes away.
- **Half a backup.** The first version of this undid a split whenever its new dataset was nowhere. A worker that died while it removed the backup, and a student who then deleted the new dataset, were enough: the old dataset, whole, was replaced by what was left of the backup, and every take was gone without a word. The check before the release found it. A backup loses its name now before it loses a file, so whoever finds one may trust it. Weighed against it: the journal removed first and the backup after it cures the split alone, and a dataset the student deleted still came back as half a one.
- **A torn picture** counted as one: a take without its last picture was whole, and the healthy take in front of a torn first picture had „11 packets for 10 frames“, for which the repair refused everything as „nicht an den Episodengrenzen geschnitten“. FFmpeg's plain „no“ (-1) for a video without its index was read as „not permitted“, and the repair answered „gerade nicht“ for ever.

### 2026-12-24, `release/2.41` on top of 2.41.14: a new tag detector looks at an empty picture first (port of `main`'s)

- **Why.** A server test run died with a segmentation fault in `pupil_apriltags`' `detect`. The robot's node builds its detector the same way, so a student's „Greife“ could have ended the node once in a while, at its first look after a start.
- **The fault is the library's.** AprilTag 3.1.0 starts its two threads inside the first detection. `workerpool_add_task` fills the task list without the lock; at the ninth and the seventeenth task `realloc` moves the list, while a thread that started late holds a pointer into it. A picture of 400 rows makes 19 tasks. Version 1.0.4.post11, which the native app uses, has the same C source.
- **Why an empty picture closes it.** 4 rows make 3 + 1 tasks, then two runs without any: the list is made once and never moves. A run ends when both threads have counted, so after it both wait for the signal that `workerpool_run` gives under the lock, when the list is complete. A model of the pool that walks every interleaving says how sure that is: today a first real picture needs no coincidence to read a freed list; after the empty picture it needs four in a row, one in each run, each in a gap of a few instructions.
- **What remains.** Those gaps are in the library (`end_count = 0` is written before the lock is taken: a thread that counts there counts twice, and a run ends early), and on ARM a thread can see the list's new length before its entry. Both can still hit the empty picture itself. Its width decides how often: 4 x 2560 died 22 times in 2.9 million on a busy Mac, because its threads start just when the tasks come; 4 x 32767, the widest the library takes, never in 840,000 (Mac, Linux, Intel code). It takes 0.3 ms.
- **Measured** with the same picture and a new detector each time, in Python on the same Mac: without the empty picture 31 crashes in 34,200, with it none in 52,900. From a C program in Linux on ARM, freed memory overwritten: 57 in 93,000 without it, none in 105,400 empty pictures. The detections of the 27 different pictures the tests show the real detector (473 tags) are the same to the last bit with and without it.
- **Small pictures are no way out.** Under 4 rows or columns the library reads beside its buffer; below 2,560 columns (at 4 rows) it writes 8 bytes into a smaller block (`mem_pools`), which the address sanitizer shows.
- **Not taken.** One thread for the empty picture alone: the library throws the pool away when the number changes, and the race moves to the first real picture. One thread for good has no race at all and gives the same bits, but a cluttered picture of 1920 x 1080 takes 60 ms instead of 37 on a fast Mac; that needs a look at the calibration's and the programs' waits first.

### 2026-12-24, `release/2.41` on top of 2.41.14: a take is its files, neither its number nor its table row (port of `main`'s)

- **What the second look found.** The repair below closed what it was made for (kills, power cuts and full disks lost no take any more), and „Reparieren“ itself threw two kinds of whole takes away.
- **A torn table row.** On a really full disk 2.41.13 broke 55 of 70 datasets, and in 28 of them the only torn file was one small one: the newest take's row in the episode table. Its rows and its videos are whole, and the repair deleted them with the old copy, for good. The row is made again from the take's own files. LeRobot numbers them, and it opens the table's file when the last video is in its place; with a torn one no release opens the dataset for another lesson (tried with 2.41.9 to 2.41.13), so rows and videos of one number are of one save. Where no table file is there at all, that proof is missing, and the take stays out and is named: rows of one take with the pictures of another would train without a word. A whole lesson of 2.41.9 or older, one file of each kind, is made again the same way: its takes lie in the videos in the order of the rows.
- **Two takes with one number**, left by a save that failed between the table and `info.json` and the lesson after it: the second was taken for a row written twice, four of five were kept and nothing was said. A take is known by its number and its files now.
- **What the student is told.** A dataset without a take (every „Beenden“ in the warm-up leaves one) says „Noch keine Episode.“ and no longer „Unvollständig … Reparieren“; one of the old format is no longer sent to a button its card does not have; an upload no longer blames the internet for a bad block; a dataset that never answers can be deleted after two minutes; an episode a Start took back is named although that Start is then refused.
- **What the made row says:** all 107 columns; the numbers of the arm to less than a millionth, the pictures' mean to 0.0075 of 1, because it comes from the video. No training of ours reads those: LeRobot normalises pictures by ImageNet's numbers.

### 2026-12-24, `release/2.41` on top of 2.41.14: recordings that call themselves safe are safe (port of `main`'s)

- **What was wrong.** A recording's save is one step for a student and a dozen changes on the disk for LeRobot. When one of them failed (a full disk is enough), the recorder closed the rest, took „closed“ for „whole“, removed the crash marker and said „gesichert“; LeRobot could not load that dataset and the upload said to delete it. A power cut took up to the last half minute of saved episodes, in 18 of 94 cuts after a lesson the whole dataset. A lost old file made LeRobot fetch the Hub's older copy over the newer one. „Reparieren“ gave up on a whole dataset for one bad take, and one „too many open files“ cost it an episode it called damaged.
- **The save.** What SQLite does with its rollback journal (`save_journal`): the recorder notes what the dataset holds at a Start and after every closed episode, and after a failure puts exactly that back. The proof is the comparison with the note, no answer of LeRobot's. The order on the disk is SQLite's too: the episode, its files flushed, the note in the crash marker, and only then LeRobot opens the dataset again. After a hard end the note decides before anybody looks at the data.
- **Damage locks nothing.** Who finds a dataset damaged notes it in the sync record, bound to the content; the card offers „Reparieren“ beside everything else, and that keeps every take that proves whole, names the others, and makes `stats.json`, the task table and even an emptied `info.json` again from the takes. A Start records on no dataset that does not hold what it counts: that made two lessons unrepairable.
- **What the robot cannot read just now is no verdict**, by one list for every reader (`utils/platform_compat.py`, the part of `main`'s module the images need). Two readers are this release's own: the framing of the tower camera and the merge check. „Unknown“ refuses nothing there, so one read error would have put two framings into one dataset.
- **Measured with this code** and LeRobot 0.5.1. The numbers and how they were made: `main`'s changelog, 2026-12-23 and 24.
- **What stayed out:** everything for the native Windows app (generations, files another program holds). The robot and the page of this release belong together.

### 2026-12-23, `release/2.41` on top of 2.41.14: an upload asked for while the idle worker ends is no longer lost (port of `main`'s)

- **What was wrong.** The node stops its upload process 2.5 s after the last task. It asked the process to stop, waited for its end (0.29 s measured, at most two seconds) and let go of it only then; in between it looked alive and idle, so an upload the student started in that moment went into the queue behind the shutdown signal. The page said „wird hochgeladen“ and then nothing. The recording stayed on the PC. The fault is as old as the idle shutdown; 6 of 6 uploads placed into the moment were lost in `main`'s robot tier, and the worker of this branch loses them the same way.
- **Now** the node takes the worker and its timer out of itself first (`_take_hf_api_worker`) and stops them afterwards, and `HfApiWorker.send_request` and `HfApiWorker.retire` share one lock: whoever asks during a stop starts a new worker, a worker that ends or works refuses with the message the page already has. The same closes its neighbours: a cancel's late clean-up threw away the worker a new upload had started, two callers at once could start two workers, a dead worker's timer ran on, and the end of the upload it died with was never told when the next came within half a second. `test_hf_worker_loses_no_task.py` holds the stop open and fails on the old code.

### 2026-12-22, `release/2.41` on top of 2.41.14: a program that prints without a pause meets its 10 minute limit (port of `main`'s)

- **What was wrong.** `CodeProgram._event_loop` asked for the 10 minute limit (`CODE_RUN_MAX_S`) and for the stop flag only after 0.25 s without a frame, so a student's program that prints four times a second or more met neither. „Stoppen“ worked all the same, because the manager also sends the kill on a connection of its own; the limit had no second way.
- **Now** both are asked before every frame. Measured with the real supervisor in a Linux container, the limit set to 3 s: a loud program ends after 3.4 s (before: still running at 20 s), a stop under a flood takes 0.31 s as before, 400 prints and a normal end lose no line, a paused debugger behaves as before. A program that ends in the very moment its limit passes, with its output still unread, is reported as timed out.

### 2026-12-22, `release/2.41` on top of 2.41.14: tag corners without the corner search (`fix/tag-corners-r241`)

- **What was wrong.** `Perception` ran `cv2.cornerSubPix` with a fixed 11 × 11 px window on corners `pupil_apriltags` had already fitted from the tag's edges. On the tower's small tags that window reaches the inner cells, and on a 30 mm cube label (24 mm tag, 3 mm white margin) the label's rim: single corners jumped by a pixel and more. The corners it could not polish were moved by −0.4 px. Both are gone: every corner is the detector's own, moved by −0.5 px.
- **Why −0.5 and not −0.4.** The bundled detector's source counts a pixel's centre at i + 0.5 (its edge sampling and its line fit both), OpenCV at i. Measured over 200 random places, sizes, blurs and turns: +0.499 px, standard error 0.002. Decision A13's „about +0.4“ (+0.3 … +0.5 per reading) came from upright tags with their edges exactly on pixel borders: the detector samples across an edge in quarter pixels and truncates, so all samples of such an edge fall alike and the reading moves by up to a quarter pixel; any other place or turn averages it out. Blur, size, JPEG quality and contrast do not move the mean.
- **Old against new per tag, p95** (the product's tags at their real size through the contract camera with the kits' lens spread, blur 0.6 px, tone curve 2.2, noise 2, JPEG q90, no sharpening; centre mm / angle °): cube 0.46 / 1.17 → 0.08 / 0.15; cube on a dark table 1.65 / 2.84 → 0.08 / 0.13; mat 0.22 / 1.35 → 0.15 / 0.17; fixture 0.11 / 0.23 → 0.09 / 0.19; arm-check target 0.13 / 0.22 → 0.08 / 0.13; Kamera-Tafel 0.24 / 0.30 → 0.17 / 0.15. With the real pictures' sharpening a cube on a wooden table reads 0.67 / 3.10 → 0.10 / 0.20. The order held over 18 conditions (blur 0.5–2 px, motion, noise, q80/q95, uneven light, glare, dark, sharpening). The old corners were ahead only with blur of 1 px and more on single tags, by at most 0.2° or 0.1 mm at 2 px, which the real camera (0.45–0.85 px) does not show. Windows that follow the cell size (0.5 and 0.8 cells) lost to no search at all.
- **Whole kits** (100 per arm, every tag drawn and read by the real detector, the product's own arm check, mat check and gates): how many more good kits pass depends on how the camera sharpens. Drawn without sharpening: V1 39 → 94, OMX 84 → 96 of 100. Drawn by an independent renderer fitted to the edge profile of the two real pictures (a dip of about 12 % below black, 4 to 7 % above white): V1 70 → 90, OMX 93 → 92 of 100. With a strong halo, coma and JPEG q60: V1 35 → 35, OMX 36 → 31 of 40. So on the OMX acceptance may not rise, and with a strong halo it falls. What improves in all three is the reading on the accepted kits: grasp error p95 V1 2.26 → 2.13, 2.07 → 1.99, 2.28 → 2.07 mm, OMX 1.99 → 1.90, 1.87 → 1.72, 1.96 → 1.63 mm. A target that slips 1.5 mm and a fixture label 1.5 mm off stay refused every time (50 of 50 without sharpening, 40 of 40 with the real edge profile), a mat buckled by 4 mm 45 → 44 of 50 and 37 → 37 of 40. The hand lens step refused 12 of 60 flat boards with the old corners and none with the new (with the real edge profile 4 and 3 of 40); a 10 mm bow stays refused. No gate was changed.
- **Stored calibrations stay valid.** The old corners had no common direction on average, so a calibration made with them reads the same cube 0.13 mm (median) and at most 0.53 mm elsewhere, with no systematic shift (mean 0.006 mm). A pending handheld lens (`intrinsics_handheld.json`, the one file without a contract hash) differs over the picture by 0.67 px in the median, 2.6 px at most; its centre sits about 0.3 px elsewhere on average, which the pose takes up. A rig without a tower kit runs no tag detection on the real arm (its program start is refused) and the simulator invents its detections.
- **Tests.** `test_perception_corner_accuracy.py` (new) draws the tags sharpened like the real pictures; each of its five cases is red on the old code on each of 25 seeds (drawn without sharpening only the cube on a dark table was). A cube on a light table is no case: the two hardly differ there. `test_perception_pixel_convention.py` holds −0.5 everywhere in the picture. In `test_autocal_handheld_board.py` the case „a view moving within its exposure fails its own check“ is now „a board still sliding gets no photo“: the photo's RMS caught motion only through the corner search's own noise, and not reliably (20 ms exposure: 16 of 16 views passed at 0.1 m/s, 6 of 16 at 0.2 m/s; now 16 of 16 at both); the rest rule keeps a sliding board out, and the test now holds that with the real detector. It is no guard against motion in general: a sway in step with the looks passes it (104 of 3000 random sways faster than 0.1 m/s at the looks), and mostly passed the old photo check as well (116 to 128 of 128 photos of strongly swaying boards, now 125 to 128).

### 2026-12-22, after release 2.41.13 (maintenance, `release/2.41`): nine repairs from the architect review (port of `main`'s)

- **D1, the update dialog locked itself.** `os.startfile` raises when the student declines the administrator prompt (WinError 1223) or Windows forbids it. Both buttons of the non-closable dialog were disabled for the attempt and nothing gave them back, so the PC was locked out until the program was killed. The start now returns its German reason and ends like a failed download; a retry checks the SHA-256 of the file already downloaded and starts it again. A retry that finished after „Ohne Update fortfahren“ still started the installer in the middle of the lesson; a closed dialog now starts nothing.
- **D7, a dead socket could close a healthy one.** The handlers of `rosConnectionManager._openSocket` changed the manager's state without asking whether their socket was still the current one, and the 10 s connect timeout left its socket open. The fix names one socket (`held`). It uncovered two older faults the test double had hidden, because `fakeRoslib` let a closed socket open: a refused FIRST attempt was never retried, and each refused call of a page started a reconnect loop of its own.
- **D10.** A session that ended without „Abmelden“ left the task name, the Benutzer-ID and the program for the next student. StudentApp now compares the person: another user id drops what a sign-out drops, the same student coming back finds everything.
- **D11.** An occupied port at „Umgebung starten“ was logged in Docker's English; it is one German sentence with the port and the way out now.
- **D12.** No error boundary stood around the app, so one render error gave a white page; one stands in `index.js` now.
- **D14.** `EbUI.Pill` dropped the `title` it was given; the workgroup chip's hint never showed.
- **XAMPP's page could be opened as EduBotics'.** With port 80 held on the Windows side Docker reports nothing, and the check took any 200, a followed redirect included, for „bereit“. It now knows EduBotics' page by its title and root element, waits the whole time in case the foreign page gives way, and then ends the start with the German port sentence. Two older faults went with it: an answer that is no HTTP raised out of the check, and on a PC with a proxy urllib asked the proxy for localhost.
- **„Stoppen“ stayed disabled after a failed start that left the containers up** (found by the independent check; older than the port-80 sentence for every other late failure). Only closing the window stopped them. The button follows the containers now. „Stoppen“ had never been usable with `running` False, so a new start locks it, no start or reset runs beside a stop, and „Abbrechen“ in the V1's tower question gives back the buttons that were there.
- **„Nur Cloud“ ticked during a robot session left the arm energised** (found by reading the code while fixing „Stoppen“). The checkbox was read live wherever the program asked what is running: „Stoppen“ and closing the window then stopped the web container alone behind „Alle Container gestoppt.“, and the V1's fall question and the scan's warning were skipped. What was started is a snapshot now, the checkbox is frozen while anything runs, and every stop is the whole `compose down`. Measured with the shipped compose files and stand-in images (Docker 29.10.1): for a cloud-only session `down` takes 0.4 s like the old `stop` + `rm`, with the GPU file too, and keeps all four volumes. The same measurement showed that a cloud-only start left a robot environment from before running beside it; it stops everything first now. „Daten zurücksetzen“ over containers a failed start left up would also have dropped the arm without the question; it waits for „Stoppen“.
- **A stop that failed was reported as done.** „Stoppen“ ignored the answer of `compose down`: failed, or past its 120 s, the log still said „Alle Container gestoppt.“ and the button stayed grey over an arm that could be energised; closing the window said nothing at all. Both say so now, the button stays live, and the window still closes. Red on the old code: 4 of 5 new cases.
- **The same fault in the scan, the launch and on the Orange Pi** (found by the independent check, which ran the shipped methods in thousands of random orders; all older than this round). „Arme scannen“ and the launch dropped the answer of `ensure_environment_stopped`, so a scan said „Laufende Umgebung wurde für den Scan gestoppt.“ over a running arm and greyed „Stoppen“; the function raises now. „Daten zurücksetzen“ stayed live through every normal session, because only a refresh that a good start never triggers greyed it: one confirmed press dropped a V1 under the tower without its question. A `docker ps` without an answer counted as „nothing runs“ over containers a failed start had left up; an `up` that ran out of its time after starting the arm was the last such case, found by replaying the check's orders on the fix. After the fix 48,000 random orders in four fault mixes show none of its faults (before: 485 of 12,000 for the reset alone). The Pi ignored the exit code of `compose stop` and trusted `rm -f`; measured with Docker 29.10.1 and compose 5.8.1, `rm -f` leaves a running container running and answers 0. The re-check then found the opposite fault too: a stop that finished behind its 120 s left the fields frozen until „Stoppen“ was pressed once, and a daemon that refuses the connection still read as „not found“. The repair of the first freed the fields too early: a scan pressed while a start still loaded its images found nothing up, said so, and the arm came up behind it. A table of every pair showed more of the kind (a start during a scan, a scan during „Stoppen“, a repeated system check over a session), so the five that work on the containers now exclude each other (`_stack_busy`). Replayed with real Docker, a stop during the leader switch's restart never left the arm's container up (14 moments).
- **Port.** The changed files of D1, D7, D11, D12, the port-80 check, „Stoppen“ and „Nur Cloud“ equal `main`'s. D6 (the erasure order, with the model that is published during it), D15 (the legacy client contract) and the teacher web's half of D10 concern only `main`: this branch deploys no cloud and no teacher web and holds no contract.
- **A stop needed threads that Windows can refuse** (found by the independent check with CPython's own Windows pipe code; older than this round). `compose down` ran with pipes nobody read: each takes a thread on Windows, and after the 120 s `subprocess.run` waits on them without a limit. Its output goes nowhere now, and a container's status without a thread to read it is „no answer“. The four questions the launch asks before its clean-up take a refused thread as „no answer“ too; before, one refusal ended the launch check over an arm an earlier session had left up.
- **Every start after a „Stoppen" ran without the keep-alive** (found while following up the independent check's note that a refused thread can cost it; since May 2026, 1b99de25). Only the launch check started it and „Stoppen" ended it, so „Stoppen" and „Umgebung starten" in the same program left nothing that keeps WSL awake: by Microsoft's defaults an idle distro stops 15 s after its last `wsl.exe` and the VM after 60 s, and Docker, the containers and the attached arms go with it. The second session itself was not tried on a Windows PC. „Stoppen" leaves it running now, as it runs before the first start, and every start asks for it again. The check of this fix found two more: with two callers a repeated system check and a start could each start a child, and one outlived the window (4 of 15 offsets, with real processes; a lock ends it), and a start over a distro that was still booting Docker failed, or took the silence for a stalled download. A start waits for Docker now, as the launch does. The check of that wait found one more: a start that ended before its `up` kept the new choice (cloud-only, the robot type, the tower box) as what runs, so „Stoppen" over a V1 an earlier session had left up asked nothing. Such a start gives the old values back.
- **Not run on a real Windows PC**: the administrator prompt, `os.startfile`, the dialog's layout at Windows' scaling, XAMPP on port 80.

### 2026-12-20/21, release 2.41.14 (`release/2.41`, ported to `main`): the camera tower on the real lens

**Why.** The tower kit's contract assumed a lens the real camera does not have: 2.41.12 carried `LENS_NOMINAL` f 1037.8 px (an equidistant guess), while the rig's ONE Innomaker U20CAM-1080P-S1, calibrated three times, read f 1231.5 / 1267.2 / 1270.5 px (R1 stock / R4 refused / R5 with the photo limit loosened to 0.65, 2026-12-12/13, D29), k1 about −0.13. With the real lens the picture is narrower: fixture marker 481 sat 4.8 px from the rig picture's border, the V1 mat's far field tags 404–406 left the top of the picture, and the Kamera-Tafel's P4, R1, R3 lost two tags. Release 2.41.14 re-derives everything that read the old lens (BUILD-SPEC-2.41.13, owner decisions D1–D30, P1–P9 accepted as recommended).

- **The contract (revision 7, WP-K1/K2).** D2's fixture markers in plate 13b's 35.00 mm pockets (481 (−46.5, 121.0), 480 (−75.0, 157.5) mm, 46.3 mm apart instead of 74.3); `LENS_NOMINAL` from that one camera (f 1251, the midpoint of R1 and R5; cx 979.5 placed by choice between the image centre and its ~1004; cy 539.5, k1 −0.135, k2 −0.005); `LENS_BAND` per axis (f 1150–1300, cx ±60, cy ±40, aspect ±1.5 %, k1 −0.20 … −0.05, k2 ±0.05), the strict lens gate (P4; since fix round 2 the arm check accepts it widened by its own measured error); P-4 holds over the whole band, P-5 and the residual constants only on the production population (band-uniform: V1 0.342 % of kits below six field tags, Wilson 0.308–0.380 %, the calibrated V1 residual up to 17.91 mm); `OUTSIDE` the largest 4:3 window 1440 × 1080 at (300, 0) (D4, P1); P3's `block` grown to the printed top part (its −y face at 119.0 mm); P9's V1 mat tags 404–406 nearer (r 0.371 / 0.367 / 0.365 m: the spec's 0.365 for all three put 404's card into the printed zone, so each sits as near as keeps its card 2 mm off it); the guard's constants re-derived (below). `contract_hash` 0087eb45 → 533f01ad: every stored calibration is refused once (`needs_arm_check/contract_changed`).
- **The recorded picture (WP-W).** Two stages, one shared stage 2: the half-size image (the camera JPEG decoded at half size, or a decoded frame resized `INTER_AREA`), then the 720 × 540 crop resized to 640 × 480 by `STAGE2_INTERP` (built as `'area'`, provisional until W-G1; `'linear'` since the owner's decision Q1 of 2026-12-21). The two paths agree to max 2 / mean 0.14 levels on the self-test's tag frame and max 5 / mean 0.24 on the rig's real frame (2.41.12's derivation: 7 / 0.29); the self-test's limits were measured on OpenCV 4.6, 4.10, 4.13 and 5.0 (the GUI's) and set at twice the worst; the goldens are identical on all four. An outside pixel (u, v) is the capture pixel (2.25u + 300.625, 2.25v + 0.625). Profile ids `9ea91e4e21e0` (q 80) / `2596ef50c5e3` (q 95) with `'linear'` (`'area'`'s `1c54ab754981` / `6fd28036e598` never shipped).
- **The framing rule (WP-F, P8).** One `tower_v1` name now covers two windows, so a resume is also judged by the framing its stamp's `profile_id` names (`scene_provenance.framing_refused`, after D58, before the record rule), and Daten refuses to merge two framings. No field kit recorded under 2.41.12's window; the rig did.
- **The lens gate (WP-L).** `arm_check.lens_band_gates` replaces `PP_MAX_PX` / `ASPECT_TOL` / `K_MAX` for the handheld solve; the arm check reads it widened by `ARM_CHECK_LENS_GUARD` since fix round 2 (D-M3). The simulator draws the real lens (`production`: f ~ N(1251, 1.5 %), cx σ 20 px, cy σ 15 px …; `band_uniform` as the stress case). Behaviour found on the way: a +1.5 % refocus of the stored lens is now `tower_displaced` on the OMX too (its threshold ~1.44 %).
- **Small items (WP-R).** A refused arm check or handheld solve logs its failing gate with the reading and the limit; `FIXTURE_HIDDEN_DE` asks for the arm at HOME (the V1 can hide 481 in 31 of 1440 zone poses); the note `zone_outside_window` (and one `[WARNUNG]`) after an arm check or skip whose camera leaves part of the zone at cube height out of the recorded window (data quality, never a refusal); one border rule at the calibration's one intake (`service.detect_tags`: a tag within 8 px of the frame's border is dropped; a cut tag decodes with 0.8–5.7 px corner errors).
- **The Kamera-Tafel (P-8).** P4 → (0.11, −0.30), R1 → (0.06, −0.20), R3 → (0.08, 0.28): the smallest moves that pass the table plan's screen again on the real lens (the rig camera's three calibrations too), robustness confirmed over 4000 placements.
- **The guard's constants (P-1 … P-3).** The residual tool is rebuilt in the repository (`test/proofs_2_41_13/run_tower_residual_mc.py`, the product's own arm check, chain and guard). On revision 6's contract its per-cell medians match revision 6's without bias, while its maxima miss the spec's ±0.5 / ±1.0 mm, which revision 6's own unmodified p01/p04 miss too when re-run for more seeds (its calibrated V1 maximum spans 11.44–13.66 mm over seeds 0–5, its uncalibrated OMX maximum 17.8–25.1 mm over seeds 0–9); the OMX's calibrated tail sits 0.25–0.86 mm above revision 6's, not from the boxes or the frames (identical to revision 6's to 0.1 mm / 1e-16): the heavier tail comes from the calibrated chain (the product's `ArmCheckModel` against revision 6's `Est6`) or the non-arm truth terms; the root cause is open, the direction conservative. (This entry first blamed the boxes; corrected 2026-12-21 by the verify report's M5.) The uncalibrated port agrees with revision 6 within 0.33 mm at p50 and p99. The build spec's stop condition fired by its letter (three maxima outside its tolerances); the verifier accepts the reproduction on the merits, the owner confirms (`out/p1_compare_r6.json`, the implementation and verify reports). The new sample (production lenses, the base re-mounted after the arm check, the labels' print registration) sets `TOWER_RESIDUAL_SERVER_M` 13.0 / 10.0 → 14.5 / 11.5 mm, `TOWER_RESIDUAL_UNCALIBRATED_M` (and the V1 driver's twin) 26.0 / 19.5 → 29.0 / 23.5 mm and the OMX's `TOWER_DROOP_KAPPA` 1.8 → 2.0; on held-out seeds 2–5, counted per distinct arm (600 per kind), after the arm check 3 V1 arms exceed the new 14.5 mm, all in stress cells (max 15.12 mm), against 19 over the old 13.0, and no OMX arm (6 over the old 10.0); before it 1 V1 arm exceeds 29.0 mm (31.1 mm; 7 over 26.0) and no OMX arm (6 over 19.5). Each constant is a 300-arm sample maximum + 0.5 mm, a p99-class bound by Wilks. Since the arm check's guard band (D-M3) the 300-arm sample holds one V1 design arm at 14.90 mm (`inl02`, seed 0 trial 128) and one OMX stress arm at 11.57 mm (`zero2x`, seed 1 trial 124), both refused as `lens` before: the rule would give 15.5 / 12.5, the owner kept 14.5 / 11.5 until his bench results (2026-12-21); the held-out arms are unchanged. (This entry first counted „4 of 5 854“: cell rows that share one arm; corrected 2026-12-21 by the verify report's M1.) κ V1 2.6 is exceeded on held-out seeds (2.79), at most 0.28 mm of sag uncovered. What they move: the V1's calibrated HOME ↔ observation pose 11.2 → 9.7 mm (the skipped V1's 0.1 mm unchanged: its open claw binds at the block's level-2 cells), the uncut zone's refusals 48 → 52 (V1) / 87 → 91 (OMX) and none in the cut zone, the V1 driver's limp starts 605 → 608 refused and none placed (smallest placed margin 30.1 → 27.0 mm); the runtime budget p99 15.8 ms per leg. The lean stays 17.5 mm: the mat check's lens error across the axis is at most 6.24 mm over 7 200 kits per arm (revision 2: 6.6 mm), (10 + 6.24) / cos 18.8° = 17.15 → 17.5.
- **Proofs** (`test/proofs_2_41_13/`, outputs in `out/`, never collected by CI): P-4 the view (fixture markers ≥ 97.6 px inside the picture for the rig camera's three calibrations, none lost in the production population, the zones at cube height inside the window in ≥ 99.45 % of band-stress kits, sight lines ≥ 102 mm from the arm); P-5 the field tags (V1 0.214 % → 0.453 % of kits below six field tags with the real lens and the 8 px border; 0.245 % with P9 (Wilson 0.216–0.278 %): under the spec's limit 0.25 % by its point estimate, not distinguishable from 2.41.12's 0.214 % at 95 %; RG-MAT and RG-10 on real kits); P-6 the tower-pose fit (R33: a label 3 mm off at right angles now moves the column 4.74 mm, the largest unseen offset 3.29 mm); the limp-start acceptance set re-judged by a repository port of `ref_server.py` (605 / 93 / 30.1 mm held with the grown block alone; 608 / 93 / 27.0 mm with the new residual).
- **What only hardware shows** (KNOWN-ISSUES): W-G1 (the node's CPU on a Pi, RG-6), RG-2 with the new band, RG-2H with a print-shop board, the per-camera production check (P6), RG-9's lens height (the rig camera's lens sits 12–15 mm above `LENS_F`).
- **Fix rounds after the verify report (2026-12-21).** Round 1 corrected the record: R32 per distinct arm, the OMX P-1 tail's cause, P-5's and κ's statements, X7's bar (main), and a Windows + Pi merge keeping its framing. Round 2 carries the owner's decisions (2026-12-21, "relatively loose rules until the bench results are in"): **D-A** keeps the residuals and κ as built and accepts stop condition 1 on its merits; **D-M2** turns the tower with the arm check's mat slopes exactly as the arm (`fixture_guard.make_guard`, R_t about P0; the node passes the stored `tilt`), so P-2's res_W now equals res_A on every kit (round 1: up to 23.75 against 14.00 mm); **D-M3** gives the arm check its own acceptance, `LENS_BAND` widened per key by its measured estimation error (`arm_check.ARM_CHECK_LENS_GUARD`, the larger of 2 × p99 and the maximum over both production populations; no k2 range), which took its `lens` refusals of genuine cameras from 1.4 / 5.6 % (box-centred) and 4.8 / 9.0 % (rig-centred) to 0 of 1 100 on the sizing and the held-out seed; the strict band stays the production check's and the Kamera-Tafel's; **D-M4** states the production check in capture pixels and adds (b) and (c) to the owner's measuring tool. The guard band lets kits through that the strict band refused, and two of them carry larger residuals: P-2's sample now reads 14.90 mm (one V1 design arm) and 11.57 mm (one OMX stress arm), the rule would give 15.5 / 12.5, and the owner kept 14.5 / 11.5 until his bench tests decide. A merge keeps its one known framing beside unknown ids (m9). The decisive proofs (P-2 … P-8 and the lens tables) re-ran on the code-final head with clean trees; P-3's lean (6.239 mm, 17.5 kept), P-4, P-5 and P-8 are unchanged.
- **Round 4: the window research (2026-12-21).** A research architect re-derived the recorded picture against ACT, SmolVLA, pi0 / pi0.5, world models and Roboter Studio (plan folder `RESEARCH-WINDOW-2.41.14.md`, 13 probes) and kept 1440 × 1080 at (300, 0) → 640 × 480, the contract unchanged. Two changes followed. WP-1: the split, the studio picture's decode and the workflow runtime's frames decode without the EXIF orientation (`IMREAD_IGNORE_ORIENTATION`), as the cloud decode and cv_bridge always did; before, a tag turned the picture by 180° (3), mirrored it (2, 4) or transposed it (5–8, refused as the wrong size); measured on OpenCV 4.6, 4.10, 4.13 and 5.0, the self-test re-proves it with orientations 2–8, and one fence holds every product decode to it. WP-2 (owner decision Q1): stage 2 is `INTER_LINEAR` (about a ninth of `INTER_AREA`'s stage-2 CPU for 0.14 dB that the codec's 4–6 dB swallow), ids `9ea91e4e21e0` / `2596ef50c5e3`, the same framing as the area ids (`FRAMING_TEMPLATES` appends, never replaces); every product build gives the same bytes (measured on CI's 4.10, the GUI's pin 5.0.0.93 on Linux x86_64 and the Pi's apt 4.6; the GUI's Windows wheel inspected, not run: an ipp HAL, no KleidiCV), and only aarch64 wheels with ARM's KleidiCV 26.x HAL round it one level apart (a second golden pair, chosen by the KleidiCV version; round 5 corrected round 4's „OpenCV 5.0, the GUI's lock“); the self-test limits held. Owner decision Q3: the V1's HOME gripper and high lifts over the far edge leave the frame top, accepted with the re-aim as trigger. Corrected: R1, R4 and R5 are one rig camera calibrated three times, and `LENS_NOMINAL`'s f is the midpoint of R1 and R5, its cx placed by choice.
- **The kit guide for the first kits, which go to schools with an OMX (2026-12-22).** `docs/TURM-KIT-AUFBAU.md`, `tools/classroom_kit_README.md` and the Pi runbook still said the kit mounts from 2.41.0 and the OMX mount follows. Now: update to 2.41.14 first; the OMX stands on its new base (base B's pin and screw holes, joint 1 unmoved, joint 2 97.5 mm above the base's bottom face), and EduBotics says how a school's arm gets onto it; before „Roboter aktivieren“ or „Grundstellung erneut anfahren“ the OMX points forward (neither checks the tower); „OMX – Voll“ switches the leader off before the arm check (the leader gate refuses the check's program); one arm check per robot type, only the last one kept (`autocal/store.py`, one `arm_check.json`). Also corrected: the V1's stop advice named a „Steuern → Grundstellung“ that never existed (the dialog says „Grundstellung erneut anfahren“), the V1's scan button is „Arm scannen“, its tower hint disables „Roboter aktivieren“ instead of replacing it, recording and training are „OMX – Voll“ only, and a Pi shows its version only while an update is offered. Guide text only: the poster, the print files and the contract are unchanged.

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): tagged; the W5 split proven on GitHub

- **What.** The owner's conditional go (2026-12-21, answer 4a) held: the final verification passed and the three installer proof runs were green (W5 on `main`'s P19b branch, run 50720533306; the canary, run 50725776555; W5 on the 2.41.13 branch with `version_tag=v2.41.12`, run 50720539096, the channel's v2.41.12 release identical before and after). PR #169 merged as 4dbafc47; the merge commit's tree equalled the verified head, it is no ancestor of `main`, VERSION read 2.41.13, and `release.yml`'s preflight steps run locally printed „OK: tag v2.41.13 …“ and „maintenance=true“. The annotated tag `v2.41.13` was pushed alone; `release.yml` run 50736681569 built the eight images, the installer and the Pi tarball, and the release asset `EduBotics_Setup.exe` carries exactly `publish`'s logged digest (d4cb9331…).
- **Memory.** The 2.41.13 entry says tagged, not yet advertised; the OPEN W5 entry is closed with its runs. W6 waits for the owner's hardware test.

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the poster names the three buttons that run the same scan, and the fence counts every button of the window (port of `main`'s P14a round 4b)

- **What.** The stop rule now names „Vollständig neu scannen“ (Pi) and, in the window's repair row after a failed scan, „Erneut scannen“ and „Arme freigeben (Administrator)“, each anchored at its control. One A3 page with the font sizes unchanged: the gap between two rules is 3.8 mm instead of 4.2 mm. The fence (`WINDOW_CONTROLS`) counts every control of the window whose action reaches a way the arm container stops, by its label: a new button on the scan or on stop, a relabelled one, a lambda, a nested function and a `config(command=…)` onto a safe button fail; a new button that stops nothing passes.
- **Port.** The guide, the generator, the test and the PDF are byte-identical to `main`'s (the PDF regenerates here to the same bytes, sha256 16cf5192…). Red first here: the new fence on the old poster failed 10 times; green after; the six window mutants pass the old fence and fail the new one.

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the W5 split's red-path fallback works at the final head; the 2.41.13 entry says what fix round 4 changed (FVR-1)

- **What.** The OPEN W5 entry said „this commit is reverted": since round 3 later commits edit the same files, so a revert of the port stops with conflicts (modify/delete on the two files it added, content conflicts in `CLAUDE.md` and `KNOWN-ISSUES.md`) under time pressure before a tag. The entry now takes the split out by path: the nine files it changed take `origin/release/2.41`'s content, the two it added go, and named hand edits put `CLAUDE.md` and the two entries back. The 2.41.13 entry names round 4's ports and two more checks owed before W6.
- **Proof.** On a `git archive` copy of this branch's head, the procedure leaves those paths blob-equal to 704f7fa3's, the two added files gone, and the deps-free CI checks green (the commands are in the plan folder's build log).

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): a newer push never cancels the running CI of a release branch (port of `main`'s RV2C-4, FVR-2)

- **What.** `ci.yml`'s concurrency group fell back to `github.ref`, which every push to `release/2.41` shares, so a second push shortly after the release's merge commit cancelled that commit's run and the pre-tag procedure's „ci.yml green on the push of M“ read „cancelled“ (fail safe, but a re-run). The fallback is `github.run_id`, as on `main`; a newer push to the same pull request still cancels the older run. The memory's note that the old comment was wrong and kept is gone with it.
- **Port.** `main`'s line and its `TheConcurrency` class, in `tests/test_ci_concurrency.py` (this branch has no `test_ci_firmware_build.py`). Conductor decision: now, not with 2.41.14. Red first here: two pushes to `main` and to `release/2.41` shared a group (2 failures); green after; actionlint's notes unchanged, zizmor clean.

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the window's unwarned start and reset over a leftover stack is an open entry; the Pi's idempotent start refuses only when docker is missing or silent (port of `main`'s P22 fix round 4, FVM-8, FVM-9)

- **What.** FVM-8: round 3 accepted, but recorded only in the build log, that the window's „Umgebung starten“ and „Daten zurücksetzen“ over a stack a failed start left up take the torque off without the arm-falls question; `KNOWN-ISSUES.md` now names it beside the poster, with its trigger. FVM-9: the Pi's idempotent start was said to refuse a container whose state cannot be read; `get_container_status` answers `"error"` only for a docker that is missing or silent past 10 s, a failing `docker inspect` reads `"not found"`.
- **Port.** The KNOWN-ISSUES line and the rule sentence are `main`'s words. Documents only: no failing-first test is possible.

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the arm-falls dialog's box holds focus, so Escape and Tab still work after a click on its text (port of `main`'s P22 fix round 4, FVM-7)

- **What.** `ArmFallsDialog`'s box takes `tabIndex={-1}` (as the Daten dialog's box): a click on its text moved the focus to `<body>`, after which Escape did nothing and Tab left the dialog. Tab and Shift+Tab from the box enter its first and last button.
- **Port.** The component and its test are byte-identical to `main`'s. Red first here: the box could not take focus (`toHaveFocus`); green after (136 files, 2385 + 2).

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the window's scan question asks docker on a worker, never on the Tk thread (port of `main`'s P22 fix round 4, FVM-6)

- **What.** Since RV2P-2 the scan question ran `docker_manager.any_container_running` (one `wsl … docker ps`, bounded at 10 s) on the Tk thread whenever the window's flag reads False, the usual scan before a start: a wedged dockerd froze the window. `_scan_arms_after_stack_probe` asks it on a worker under the re-entrancy guard and hands the answer back through `root.after`; a probe that raises asks; `_confirm_arm_scan_closes_window` reads the answer and asks docker nothing.
- **Port.** `gui_app.py` and the six test files are byte-identical to `main`'s. Red first here: the new tests against the old code failed 1 + 41 errors (the new signature and method missing), and the behaviour class without the helper failed „docker was asked on the Tk thread“ (1 != 0); green after (373 GUI tests).

### 2026-12-21, release 2.41.13 (maintenance, `release/2.41`): the poster fence walks every function at any depth, reads every docker spelling and counts the page's references to every stop sender (port of `main`'s P14a fix round 4, FVM-4)

- **What.** The fence read only module-level functions and counted only the page's route strings, so an agent method restarting the arm container behind a new route, a second button reusing `handleStopEnv`, a shell-line `docker stop` and a literal `["docker", "kill", …]` in a window method passed. It now walks every function at any depth (`Class.method`), reads a docker command built through the builders, as a list or as a shell line (never a docstring), judges a management command by its pair, asks poster words for a window or agent function classified as taking the arm, and counts, per file of the page, the references of every function that sends a held route (`ROUTE_CALL_SITES`).
- **Port.** The test is byte-identical to `main`'s after P22 (the page files are the same here, so the counts are). Red first here: the verifier's mutants PM1b, PM1, PM4, PM5 and PM6 survive the old fence; all six fail the new one. Not counted: the window's own Tk controls; not on the poster: three buttons that run the same scan (`KNOWN-ISSUES.md`).

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the runbook's dispatch ref is a branch; the 2.41.13 entry, the W5 entry and the two loose host limits say what is true (VERIFY-RV2-REL, the limits audit)

- **What.** RV2-REL-1: „Before every tag: prove the installer builds" says the dispatch's ref is a branch, never a tag (a tag ref overwrites that release's live installer). RV2-REL-2: the 2.41.13 entry's W6 note (each Pi updates from the 2.41.12 page, which has no warning, and the update drops the arm: outside lessons, rest the arm first). RV2-REL-3: the OPEN W5 entry states the owner's „B" (three green runs, else the old one-job W5 and the split in the next 2.41.x). The 2.41.13 entry lists fix round 3 and what it owes on hardware. The limits audit's two loose limits (the recording disk floors reading the virtual disk, no host-RAM floor) are named with their triggers (the owner decided not to add checks now). Docs only.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): W5's step pins hold a step's content, the action commits agree with the other workflows (port of `main`'s P19b fix round 3)

- **What.** RV2C-3: `test_ci_installer_split.py::STEP_PINS` hashed each step with its action's commit, so a repository-wide action bump turned the pin red although no step changed; `_pin` now reduces `uses` to the action's name and the commit is held by agreement with every other workflow of this branch (its own pins: checkout v6.0.2, setup-python v6.2.0, upload-artifact v7.0.1, download-artifact v8.0.1, softprops v3.0.0). Red first: 8 failures; green after the re-pin of those 8 steps. RV2-REL-4: `installer-build.yml`'s header no longer cites a `docs/decisions` file this branch lacks. RV2-REL-5: CLAUDE.md's `.github/` row counts 9 deploy/build workflows beside `ci.yml` (10 files in all). `main`'s „;.“ (RV2M-6) is not on this branch.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): a page registers only the uploads it started itself (owner OQ-RV2-1 = (a), port of `main`'s P21 fix round 3, the client half)

- **Why.** On `main`, a confirmed GDPR erasure deletes in the student's own Hugging Face account only datasets the student's own upload registration marked (owner OQ-RV1). Every signed-in page registered every upload it saw finish on `/huggingface/status`, so on a robot a group shares, with one class account, a classmate's recording could carry another student's mark (VERIFY-RV2-P21, RV2D-2). The owner chose (a) on 2026-12-20: from this release on a page registers only an upload it started itself, on `main` and in 2.41.13; older rows keep the ambiguity (`main`'s KNOWN-ISSUES).
- **What.** `useRosTopicSubscription.js` registers an upload only for this page's own record session's repo (`recordSession.finish.expectedRepoId`, set only for a session started here, remembered past the finish card) or its own Daten upload transfer. Red first here: 3 of 30 (another device's upload, a download transfer, a session not started here); green after; the hook and test hunks are `main`'s.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the arm-falls warnings key on the arm container, never bypass the toggle's block, take Escape; the Pi's start is idempotent; the tower stop text names a control that exists (port of `main`'s P22 fix round 3)

- **What.** RV2P-1: the leader warning closes as soon as the toggle is blocked (a recording another device starts, Vormachen) and its confirm re-checks. RV2P-2: the Pi's questions ask while the ARM container runs (a crashed server left it unwarned), „Umgebung starten“ asks too, and the window's scan question asks docker as the close button does. RV2P-3 (conductor: into 2.41.13): the agent's start is idempotent inside its lifecycle lock (whole tier running: nothing rewritten or recreated; unreadable state: 503; a running arm container only with the page's `arm_falls_confirmed`). RV2P-4 (conductor: into 2.41.13): the tower „Stoppen“ text names the Startseite's „Grundstellung erneut anfahren“ instead of „Roboter Studio → Steuern → Grundstellung“, which never existed (live since 7fca9dda, the fleet's 2.41.12 included), held to its control by the poster's fence. RV2P-5: the dialog takes Escape, keeps Tab inside, returns the focus; the window's scan question is the tower dialog's frame without the picture. RV2P-9: `RESET_DE` says „keine Hand darunter“; on the V1 under the tower the scan says the fall once.
- **Port.** `main`'s 3c72cced applies cleanly: every code and test file is byte-identical to `main`'s. Red first here: React 17, the GUI and poster modules 4 + 1 + 1 failures and 20 errors, the agent 5 failures and 1 error; green after. The rule-file lines reached this branch's `CLAUDE.md` (no decision records here: `docs/decisions/` is `main`'s).

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the poster names the self-moving glides and the half-running start; the control-path fence reads every module, verb and call site (port of `main`'s P14a fix round 3)

- **What.** RV2P-8: the poster names the Startseite's „Grundstellung erneut anfahren“, the collision dialog's „Follower in Grundstellung fahren“ and the tower hint's „Arm lockern“, and „Umgebung starten“ and „Daten zurücksetzen“ while part of the environment still runs. RV2P-6: `tests/test_classroom_kit_safety_page.py` reads every module of `gui/app` and `pi_agent`, judges docker commands by an allowlist of verbs that never stop a container (a killing shell line too: `_reset_dockerd`), follows module aliases and imported names, reads the agent's router in any test form and holds every file of the page that sends a torque-off route (`ROUTE_CALL_SITES`).
- **Port.** The guide, the test and the PDF are byte-identical to `main`'s (the test at `main`'s P14a fix round 3 with its P22 round-2 anchors; the PDF regenerates to the same bytes here, sha256 72772442…). The scans find on 2.41 exactly what they find on `main`. Red first here: 13 failures on the round-2 guide; green after.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): W5 split into a read-only build and one job that writes (port of `main`'s P19b and its fix round)

- **Why.** W5 built the rootfs and `EduBotics_Setup.exe` and attached the `.exe` in one job with `contents: write`, so pip, PyInstaller, Chocolatey and Inno Setup all ran with a token that could rewrite the release every PC and Pi updates from (and, with `RELEASES_REPO` set, the job held the channel's token). `main` split it (P19b, owner decision 2026-12-15); the owner chose to port it before the 2.41.13 tag („B“, 2026-12-20), because only this branch's tags build the installers the schools run.
- **What.** `installer-build.yml`, new: `workflow_call` only, `contents: read`, no secret, W5's steps unchanged plus a record step per product (its SHA-256 as a job output) and the rootfs checked on receipt; input `version_tag` only. `release-installer.yml`: triggers, inputs, concurrency, asset name and release behaviour unchanged; `build` calls the build with `contents: read`, `publish` (the only writer) checks out nothing, downloads the `.exe`, refuses it unless its SHA-256 equals the build's output, then on a tag push runs the unchanged channel check and attach step. This branch's own action pins throughout; `release.yml` unchanged (its `installer` job already grants `contents: write`).
- **What differs from `main`.** No canary here, so the build takes no runner inputs (`runs-on` is the pins themselves, the only form this branch's label fence reads) and no upload switch, and its upload keeps its name „Upload installer as CI artifact (always)“; the tests plant their own read-only caller instead of the canary.
- **Tests.** `test_ci_installer_split.py` (34, adapted from `main`'s with its fix round: exact keys, the hand-off steps verbatim, every other step pinned by content, the build's invariants on their own, the hand-off and versions.env steps run under bash, the `.sha256` shipped beside swapped bytes, both workflow suffixes); `test_deploy_approval_gate.py` simulates W5's two files for a tag (+1, 13 mutants); the release-channel, PyInstaller, hash-lock and licence-notice tests read the job that now holds what they check. Red on this branch's old files, green on the new; actionlint and zizmor report nothing new.
- **Not proven until GitHub runs it** (`docs/KNOWN-ISSUES.md`, the entry after 2.41.13's): the nested call starting, the outputs crossing, Git Bash writing `GITHUB_OUTPUT`, `publish`'s duration; the pre-tag proof dispatch checks all but the attach.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the memory and three comments say what the code does (RVR-5, RVR-6)

- **What.** RVR-6: the three code comments that said the cloud training reads a dataset with the platform token (`taskSlice.js`, `useRosTopicSubscription.js`'s private-Daten branch, the caps test) are `main`'s P20 hunks (the training reads every dataset anonymously, `token=False`, and its pod holds no Hugging Face credential), the one decision-file path `main` cites left out (this branch has no `docs/decisions`); the same correction in CLAUDE.md's two lines and KNOWN-ISSUES' N7 and private-dataset entries. RVR-5: VR4 names the A3 poster and says the rules are a page, not a guard; the download cleaner's exposure ends when each PC and Pi installs 2.41.13 (a PC at its next GUI start, a Pi only on „Jetzt aktualisieren"), not when W6 advertises it. The „Release 2.41.13" entry lists the fix round's ports and what each still owes on hardware. Comments and memory only: no behaviour changes (`redGreen` none possible).

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): every press that stops the robot environment says first that the arm falls (port of `main`'s P22)

- **Why.** The owner decided (REL-Q1, 2026-12-20) that the on-screen warning that the arm falls goes into 2.41.13 and `main` now: the leader toggle, „Arme scannen" / „Arm scannen" and the Pi's „Jetzt aktualisieren", like the tower dialog already warns for „Stoppen". Warning only (Rule §2): a question, never a guard.
- **What.** `main`'s P22, applied cleanly: every file it changes is byte-equal here before it, and on 2.41 the controls and their words are the same (the poster test's scan finds the same code paths on both branches, so there is no other control here to cover). „Leader abschalten (Roboter Studio)" asks first and „Leader verbinden"'s own confirmation says it; on the Pi „Arme scannen"/„Arm scannen" (and „Vollständig neu scannen"), „Jetzt aktualisieren" on the System tab and in the forced update gate ask first while the robot tier runs, and „Daten zurücksetzen"'s first confirmation says it; the window's scan question names the fall in its one question (`_confirm_arm_scan_closes_window`, `tower_stop_dialog.SCAN_FALLS_DE`, word for word the Pi's `SCAN_DE`). `components/ArmFalls/` holds the dialog (the tower's „Stoppen" dialog without the picture, which `TowerStopDialog` now composes) and the copy.
- **Red, green.** The tests first, the copy and the dialog with them so the pages fail on behaviour: 11 React tests, 2 window tests and 2 poster anchors (now at the new handlers) red, then green (React 48 in the six suites, window 6, poster 18).

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the poster for every station, A3 with embedded fonts and every way the arm falls (port of `main`'s P14a fix round 2)

- **Why.** The re-verifier RV-PROD found the poster of the first port (A4, Helvetica named but not embedded) missing the most frequent motion of the OMX kit (after „Roboter aktivieren" the follower copies the leader, on every page), a limp moment („Arme scannen" stops the robot environment) and what to do after an injury (RVP-4); its label check tied a label to any string in the app, not to the control (RVP-5: renaming the window's „Stoppen" passed); and its body text was not legible from 1.5 m (RVP-6). RV-REL found the principle missing that everything that stops or restarts the robot environment takes the torque off (RVR-1, RVR-2). The conductor decided the format (OQ-A: A3, printed and laminated by the print shop, one per station, fonts embedded).
- **What.** `main`'s poster, byte for byte: the kit guide's subsection „Sicherheit an der Roboterstation" (12 rules, each with its bold head), `tools/generate_safety_page.py` (A3, heads at 10 mm and the text at 5 mm, refused below their legibility bar; the two Inter Tight faces of `tools/fonts/` embedded, derived from the teacher web's own OFL font by `tools/fonts/derive_inter_tight.py`), `generate_scene_mat.write_pdf`'s `fonts=` (`TrueTypeFont`), and the PDF, which this branch's generator writes to the same bytes as `main`'s (sha256 fe3cebb6…). Every other kit PDF regenerates byte for byte on this branch (both mats, both targets, the fixture tags, the Kamera-Tafel). `test_classroom_kit_safety_page.py` is `main`'s, unchanged: every label it anchors sits at the same control on 2.41 (the window's „Stoppen", „Arme scannen" / „Arm scannen", the leader toggle's two buttons, the Pi's „Stoppen", „Jetzt aktualisieren" and „Daten zurücksetzen", the studio's keys), and its scan of every code path that stops, removes or recreates the arm container finds on this branch exactly the functions, callers and agent routes it finds on `main`. `test_licence_headers.py::FontLicences` covers `tools/fonts`.
- **Red, green.** The tests first: the poster test 41 failures and 4 errors, the licence test 1, then the poster files: 18 and the licence suite green. Mutants on this branch, each killed: the window's „Stoppen" renamed, the leader toggle's two buttons renamed, the Pi's „Daten zurücksetzen" renamed, a new window function that stops the containers.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): adopt only a recording; the locked card shows the session's instruction from the warm-up on (port of `main`'s P8 fix round 2)

- **Why.** The re-verifiers (RV-PROD, RV-REL) found four gaps in the P8 port, each on this branch too (the files are byte-equal to `main`'s before its fix, but for the hook's `/training/status` part and R-5's test file, which the patch does not touch): RVP-2, the student's own „In der Cloud" run passed the identity gate (its `user_id` is the form's), so its echo wrote the model's trained fps into the Aufnahme form and D4's resume check then refused the same dataset at the other fps; RVP-1, the locked card's „Anweisung" was blank for the whole warm-up of every session (the recorder's `current_task_instruction` is '' until its first frame); RVP-3, nothing held the estimate under the locked card, and an adopted session's finish card had lost its visibility; RVR-4, „Erweitert" said „Keine Benutzer-ID gefunden" during another student's recording.
- **What.** `main`'s patch (156219dd), applied cleanly: the adopt also requires `task_type` `record`; the status carries the task's own instruction list (`taskStatus.taskInstruction`), which the locked card reads; the running form carries `accountHidden`, rendered „…" under „Erweitert"; `snapshotFromWire` reads the status's `privateMode`. Nothing reads an adopted inference task on this branch either (`taskInfo.taskType`, `policyPath` and `recordInferenceMode` have no reader outside their setters and the two send mappings; only the Aufnahme calls `sendRecordCommand`).
- **Red, green.** The tests first: 8 red on this branch (the cloud run 15 vs 30, R-5, the warm-up instruction own and foreign, the card's „Erweitert" during a foreign session, the card unit, two session-snapshot tests), then the code, green: the five suites 126 passed.

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the classroom safety rules as a poster for every robot station (port of `main`'s P14a fix round)

- **Why.** Verifier V-PROD found the rules missed the moments the arm moves on its own or goes limp in normal use (VP-7: the activation glide, the arm check, the glide after „Arm festsetzen“, Vormachen's hand mode), named a button label nobody had checked (VP-10; the window's stop button is „Stoppen“, not „Umgebung stoppen“) and had no proven road to the teacher (VP-8). The owner decided (OQ-3, 2026-12-20): a printable one-page PDF, generated into `classroom_kit/`, posted at each robot station and kept in the kit guide.
- **What.** `tools/classroom_kit_README.md`'s „Sicherheit im Unterricht“ names the poster and holds the printed subsection „Sicherheit an der Roboterstation“ (the new moments and the standard classroom rules: the area clear before a start, a damaged arm stays off, a powered arm never left alone); the kit's content table lists the poster, one per station. `tools/generate_safety_page.py` renders that subsection with the kit tools' PDF writer into `classroom_kit/sicherheit_im_unterricht.pdf` (A4, one page; byte-identical to `main`'s) and refuses what does not fit one page or print plainly. The same three files as `main`'s.
- **Red, green.** `robotis_ai_setup/tests/test_classroom_kit_safety_page.py` 4 → 9: red on this branch's guide before the change (2 failures, 2 errors), green after; it holds the kit file to the generator's output for today's guide, every word of the subsection on the page, and every label the poster quotes to a whole string of this branch's app or window (all eight exist here).

### 2026-12-20, release 2.41.13 (maintenance, `release/2.41`): the locked task card shows the running session (port of `main`'s P8 fix round)

- **Why.** Verifier V-PROD (VP-6) found that during another student's recording the Aufnahme page's locked task card still showed THIS student's own form (name, episodes, fps, all locked), while the robot recorded the other task and the save name under the card named it; before E2E-08 the card had shown the running task by adopting it. V-PROD (VP-9) and V-REL (VR-3) also found two gate branches no test held: the student's own FINISHED task the node still holds (a reload right after one's own recording) and a running tick without a visibility flag.
- **What.** `useRecordController`'s `form` is, while a record session runs, that session's from the status (name, `currentTaskInstruction`, the plan, fps, `tags`, whether it uploads, its visibility, its account only when it is the student's own); the store's form, the student's next Start, is untouched. `taskStatus` gains `tags`, `selectRecordStatus` carries `currentTaskInstruction` and `tags`. The same patch as `main`'s, applied cleanly (the five files are byte-equal to `main`'s before it, except the hook's `/training/status` part, which it does not touch). KNOWN-ISSUES' Hochladen entry loses the clause the gate had made false (VR-2).
- **Red, green.** `taskAdoptGate.test.jsx` 7 → 10: the card test and the no-flag test red on this branch before the change, green after; the finished-task test holds the gate as built and fails with `robotNamesMe && isRunning`, the no-flag test with `private_mode === true` (both mutants run here). React 368 files, 6278 passed + 2 expected fail; eslint 0.

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): what it is

**What 2.41.13 is** (owner, 2026-12-15: the end-to-end review fixes released; the public Aufnahme default stays): 2.41.12 plus five ports from `main`, each its own commit with its tests and red/green on this branch (the stories below): the „Hochladen" fix (b2693c5d), the Daten player fixes (#158), the Daten cleaner fix (#166), C4-05d (a task's limit is the recorder's own), and the one identity gate for adopting a running task (E2E-08); plus the classroom safety page in the kit guide. The four version sites read 2.41.13 (`release.yml::version-preflight`'s tag and literal check passes for `v2.41.13`, simulated with the step's own script). Not in it: the private default (owner decision 2026-12-15, kept public), F3 (after BC-1). The tag and W6 are the owner's.

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): the classroom safety rules in the kit guide (E2E-13, port of `main`'s P14a)

- **What.** `tools/classroom_kit_README.md` gains „Sicherheit im Unterricht“ before the build steps (hands and faces out of the arm's reach while a program, a replay, a recording or „In der Cloud“ runs; the 12-V supply within the teacher's reach; nobody under the arm when a stop takes the torque away; long hair tied back; an adult at each station at the first runs; how a student makes an uploaded dataset private), and `docs/TURM-KIT-AUFBAU.md` links it. The owner decided on 2026-12-15 to ship kits with this page and measure the pinch force later. `robotis_ai_setup/tests/test_classroom_kit_safety_page.py` (4) holds it; red before (no section), green after.

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): the Aufnahme form is the student's (port of `main`'s E2E-08 fix)

- **Why.** The node keeps `task_info` for the life of a task, so a `/task/status` tick still carries a task another student started (a Pi shared by a class, a PC handed over); `useRosTopicSubscription` copied its name, plan, fps and episodes into THIS student's form, while only the Benutzer-ID and the visibility were gated on the identity.
- **What.** One gate: the whole adopt runs only when the task names the signed-in student (`robotNamesMe`) and is a real task (D8). Another student's running recording is shown from the status (`taskStatus.privateMode` new; `selectRecordStatus` carries `taskName`, `userId`, `privateMode`; the save name „…/<robot>_<task>" for another student's session). StudentApp's first-load rejoin reads `taskStatus.taskType`. `pushToHub` stays adopted for nobody (the Hochladen port above).
- **Port.** `main`'s diff applies unchanged. Red, green: `taskAdoptGate.test.jsx` + `rejoinRunningTask.test.jsx` with this branch's old hook, controller, selectors, slice and StudentApp: 6 of 10 red; with the port 10 of 10. The whole suite: 368 files, 6275 passed + 2 expected fail; eslint clean. Residual: two students sharing one Hugging Face account still adopt each other's task (`robotNamesMe` compares that account).

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): a task's limit is the recorder's own (port of `main`'s C4-05d, #160)

- **Why.** A Cloud-Inferenz start without an instruction sends `task_instruction: []` (`taskInfoWire.js` drops a blank one), so `DataManager._single_task` is False and `_init_task_limits` gave the task "no limit" by writing `1_000_000` into the uint16 `num_episodes` and `episode_time_s` of the page's own TaskInfo; `get_current_record_status` published that live object, the wire cut it to 16960, and the page adopted it into the Aufnahme form. The owner decided on 2026-12-14 (on `main`: `docs/decisions/D-20261214-c4-05d-clamp-now.md`): keep "no limit" inside `DataManager` and publish the TaskInfo the page sent. The end-to-end review (E2E-19, 2026-12-15) confirmed the port is needed on the fleet: even a gate that adopts only the student's own task would adopt the 16960, because the start carries the student's own `user_id`.
- **Port.** `main`'s builder prepared it on 2026-12-14: 6 of the 8 `data_manager.py` hunks of 41be5047 apply here; the two that name `UINT16_MAX` (absent here) and `_init_task_limits` (which wrote `1_000_000` here, `UINT16_MAX` on `main` since C4-05's clamp) were resolved by hand, their added lines identical to `main`'s. `robotis_ai_setup/tests/test_data_manager_task_limits.py` (14 tests on the deps-free stubs) drives every reader: red on 704f7fa3, green with the port; the real-ROS probe in the 2.41.11 reference image receives exactly the TaskInfo sent. The memory: CLAUDE.md's new rule, and KNOWN-ISSUES' dead-code line, which listed `_single_task` False and `_init_task_limits` as dead although every Cloud-Inferenz start without an instruction reaches them.

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): the download cleaner removes only its worker's own tmp (port of `main`'s #166)

- **What.** A stalled download cleaner could remove the NEXT download's tmp at the same deterministic path (a „Beide behalten" keep copy, or a sync stage's records, which `hub_sync.recover` then promoted onto the old copy). `hub_sync.download` now makes the tmp with a bare `mkdir` under the stage lock and hands it to the worker's `_claim_tmp`; the cleaner inherits that directory handle (`pass_fds`) and empties it through the handle (`dir_fd`) only while it is still at the path; a stage refuses an old tmp it could not clear (`tmp_stuck`, the student's download failure). The cleaner tests wait for the cleaner itself, never a fixed sleep.
- **Port.** `main`'s net code diff of #166 applies to this branch; one test docstring conflicted (`test_a_cleaner_from_download_a_never_removes_download_bs_tmp`), resolved to `main`'s text with this branch's child environment (`PYTHONPATH`, no `child_path.with_path` here). Red, green: `test/test_daten_download_worker.py` with this branch's old `hub_sync.py` and `download_worker.py`: 6 of 32 red; with the port 32 of 32. `.gitleaksignore` carries `main`'s C4-06 fingerprint (entry 8).

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): the Daten player fixes (port of `main`'s #158)

- **What.** The three player bugs fixed on `main` on 2026-12-14 (in every release since v2.27.0): a late answer about a clip the student left marked the next episode's clip failed (`Stage.jsx::VideoTile` now acts only while the `<video>` that failed is still in the document); a restart from the last frame started although the student had stepped, paused or changed episode (`useEpisodePlayer::createEpisodeEngine` starts it only if no pause came in between); a refused link token re-minted without end or waited forever on an unchanged token (one re-mint per episode of a tile, then „Erneut versuchen"). Plus the test fix for the two clip and two key tests that flaked for one reason (`openPlayerView` flushes the commit's owed effects inside `act()`).
- **Port.** `main`'s net code diff of #158 applies to this branch unchanged. Red, green: `DatenPlayer.test.jsx` + `episodeEngine.test.js` with this branch's old `PlayerView.jsx`, `Stage.jsx` and `useEpisodePlayer.js` and the new tests: 12 of 70 red; with the port 70 of 70. `.gitleaksignore` carries `main`'s three fingerprints of the memory fence's commits (entries 6 and 7), which a full-history scan of a `release/2.41` pull request reads too.

### 2026-12-15, release 2.41.13 (maintenance, `release/2.41`): „Hochladen" is no longer adopted from a running task (port of `main`'s b2693c5d)

- **The bug (found by C4-05d's verifier; in every release, case 1 since v2.25.0; byte-identical on `release/2.41`).** `useRosTopicSubscription`'s `/task/status` handler copied `task_info.push_to_hub` into the student's form on every running tick, the upstream ROBOTIS adopt that `private_mode` had left in 2.15.0, when a previous student's task set the next student's „Sichtbarkeit". But the flag on the wire is the recorder's decision, the starter's switch which `DataManager._upload_off` turns off when the robot's token is missing or refused (F4, since 43196db6). Measured on the old code through the real handler, reducers, controller and service caller: after the student's own session without upload, and after another student's, the next Start sent `push_to_hub: false`; after another student's uploading session, adopted while this student had „Hochladen" off, it sent `push_to_hub: true` with `private_mode: false` and the student's own `user_id`, a public upload of a recording the student had chosen not to upload.
- **The fix.** The handler adopts `push_to_hub` for nobody. While a recording runs (`running` with `taskType` `record`), `useRecordController`'s `saveName` reads whether that session uploads from the status's own `pushToHub`, which the handler already carried (`statusPayload`), so the card of a session from another tab, of another student or from before a reload tells the truth; from the terminating tick on, and during an Inferenz run, the save name speaks of the next Start, from the form. The finish card already read the status for an adopted session (`snapshotFromWire`) and the starter's snapshot plus the robot's notice for its own.
- **Design, against the alternative.** Adopting it only behind `robotNamesMe`, and never for a session the page started, would restore a student's „aus" after a reload in the middle of their own session. It was rejected on two facts: the wire cannot tell „aus" from the robot's upload-off, so after such a reload a token failure becomes the student's choice (case 1 again); and `robotNamesMe` compares a Hugging Face account, which no migration makes unique (`users.hf_username`, `user_hf_credentials.hf_username`), so two students on one account would still switch each other's „Hochladen" on. The switch is not stored at all (only the Benutzer-ID is), so a reload resets it to the default at rest as well; storing it is an owner decision of its own.
- **Red, green.** `components/Record/__tests__/pushToHubAdopt.test.jsx` (7 tests, a fresh store per test through `vi.resetModules()`): on the old code 6 red, at the adopt (on `release/2.41` too); with the adopt removed alone, 3 red at the save name (it followed the form, which no longer followed the wire); with both halves, 7 green. Mutants against the whole React suite, each killed: the adopt back; behind `robotNamesMe`; behind `robotNamesMe` and not for a session the page started; the save name from the form; the `robotNamesMe` gate dropped (also 7 tests of `useRosTopicSubscription.caps.test.js`); any running task instead of a recording; the terminating tick counted as running; the status even without a task; the robot's upload-off notice ignored (`useRecordController.test.jsx`). The file's first version imported the page's module graph inside its first test: about 1 s on an idle core, over 5 s with 36 vitest processes on 18 cores, where that test timed out in 72 of 72 runs and its late render and ticks failed the next one in 64. The graph is imported once in a `beforeAll` (60 s budget) now: 108 runs at that load passed, the first test's worst 1.27 s.

### 2026-12-13, release 2.41.12 (maintenance, `release/2.41`): a stopped camera or arm ends a cloud run; the false „liefert kein Bild"

**What 2.41.12 is** (owner decisions 2026-12-13): 2.41.11 plus two fixes, because 2.41.11 was tagged and built but never advertised (no W6). 2.41.11's acceptance sheet carries over with the version changed, plus the rows the two fixes add.

- **The stale-source rule (#143, Rule §2, owner-approved as proposed).** Cloud-Inferenz drove on from the cached last message of a camera or the follower that had stopped delivering. Now a source counts as delivering only with a NEW header stamp: after 0.5 s without one the run holds, and after 2 s it ends with the German sentence naming the source. Time lost to late ticks is subtracted, so a process stall never blames a source that is delivering. Recording's own stopped-source rule had the same race (9 of 44 false stops measured under the old rule) and now uses the same bookkeeping.
- **The false „liefert kein Bild" (#144, the owner's field report).** Roboter Studio's calibration tab said the camera delivered nothing while it worked; switching to Inferenz and back cleared it. Root cause: every reconnect makes a new `ROSLIB.Ros`, and topics stayed bound to the dead one. Now one factory, `hooks/useRosTopic.js`, makes every topic and follows the link. In the same fix: the Blockly canvas mounts the latest content (no lost edits), the mat check asks again only while unknown or when the camera starts streaming, and the server reads a silent camera owner as closed after 6 s.
- **Not in it yet:** F3 (the OMX activation gripper sign) waits for the owner's rig check BC-1. Nothing of 2.41.12 has run on a robot; the acceptance sheet lists what the hardware test must show before W6.

### 2026-12-11, release 2.41.11 (maintenance, `release/2.41`): the data-pipeline review's fleet fixes

**The version number.** 2.41.10 was tagged on `c9e67973` (2026-12-12) but its release run stopped at version-preflight: the release-mode step ended silently under GitHub's `bash -e` for every commit not on `main` (fixed in #126/#127). Nothing was built, uploaded or advertised; the tag is protected (`protect-release-tags`) and cannot move, so the same content ships as 2.41.11 (owner decision 2026-12-12).

**What 2.41.11 is** (owner decisions 2026-12-11): the first maintenance release from `release/2.41` (cut from `v2.41.9`). Since 3.0.0 `main` is cloud-only, so the data-pipeline review's fixes for the school fleet — robot images, Windows installer, Pi package — were written and merged on `main` and carried here by `git cherry-pick -x`, commit by commit in their merged order (every commit names its source; where this branch needed another wording, the commit says so in a bracketed `[release/2.41: …]` line). The cloud API, the teacher web and both Modal apps keep shipping from `main`.

**What ships.**
- *Cameras* (all of #111, with its fix rounds): the Pi tower node stamps each frame with the monotonic clock plus one epoch offset, never the wall clock timesyncd steps (MA-2); every Pi camera is asked for a constant frame rate and 50 Hz anti-flicker (the usb_cam slots by `entrypoint_omx.sh::set_usb_cam_controls`, the tower by its node; OD-CAM-4); the ingest node keeps a silent sender (no receive timeout) and publishes only whole JPEGs of 1–4096 px a side (mi-1, mi-2); the Windows capture worker reopens a camera that sent no good frame for 3 s, before its first frame only after 10 s and at least two failed reads (MA-4); the phone receiver runs each TLS handshake in its own thread for at most 10 s and closes a client idle after its handshake after 30 s (mi-4).
- *Motion* (#112's F2 and F9): every chunk after the first starts with the previous chunk's last point at t = 0 (`trajectory_builder.chunked_publish`, `dof_golden.json`'s `sim_workflow_vector` regenerated: one point more at each of its seven joins); inference puts each action on the rail at `time_from_start` 0 with the plan's next row at 1/fps (`Schedule.next_row()`), the way teleop drove the follower while the data was recorded, with `EDUBOTICS_INFERENCE_NEXT_ROW=0` as the rollback in the student, the opi and the twin compose.
- *V1 under the camera tower* (#118): a start reading up to `feetech_geometry.TOWER_WINDOW_TOLERANCE_TICKS` (4) outside its servo's EEPROM window is judged where the arm is, so „Roboter aktivieren“ is no longer refused as unjudgeable for a joint the servo's dead zone left a tick outside its window.
- *Training page* (#114, the student page's commit only): an empty „Schritte“ field is automatic and the start sends `steps_auto: true` beside the 50 000 fallback; a typed value that is not a whole number from 1 to 500 000 is refused with `STEPS_INVALID_DE`. The API half has been live since #114 merged on `main` (W2, 2026-12-11); an older API ignores the key and trains the fallback.
- *Recorder and Daten* (all of #119): a checkpoint after every committed episode (LeRobot's public `finalize()` + `resume()`), so a hard end loses only the running take; „Reparieren“ on a crashed Daten card; the boot judges every interrupted session; the seam step asserts the checkpoint's `resume()`/`finalize()` names; `CHECKPOINT_FAILED_DE`; the salvage tests in `docker-publish.yml`'s server-image step (this branch's own bullet, the prepared `a_salvage_tests_in_ci.release-2.41.patch`); `HF_DATASETS_CACHE` inside the container.
- *Cloud-Inferenz, the robot side only* (#113): `chunk_engine.decode_jpeg_rgb` ignores EXIF orientation (`IMREAD_IGNORE_ORIENTATION`), and the seven decode goldens with `test_decode_goldens.py`. `chunk_engine.py` ships in the robot images (on the robot only the tests call `decode_jpeg_rgb`) and, deployed by hand from `main`, in the Modal image, so the two copies stay equal. The Modal app's GPU list, 900 s scaledown and `smoke_test`, the API's slow-attach log and their docs stay on `main`.

**What does not ship.** F3 (#112's `00ea1c9b` and `d088234c`: the activation sync aimed at the broadcaster's command, the follower-limit clamp, the 0.30 rad gate before the spawn and `MSG_TELEOP_NOT_SYNCED`, with their tests and docs) waits for rig check BC-1; until then the OMX gripper-sign entry in `docs/KNOWN-ISSUES.md` stays open on this branch. Not carried either: #112's two `native/` rail-fixture commits (`bc7dd16f`, `6bd9c166`), #114's two cloud API commits (`ff0dbe62`, `45836814`), #122 (bench tests that exist only on `main`).

**Release-branch wording.** The native arm link, the native rail fixture and the native app's MA-1 were taken out of two docstrings, a test comment and CLAUDE.md's chunk-head bullet; F2's KNOWN-ISSUES residual names no fix on this branch. Two conflicts: KNOWN-ISSUES' 2.41.6 non-goals line (#111's N6/N7 and F9's lift of N1, both kept) and CLAUDE.md's docker-publish bullet (this branch's wording kept, only `test_v3_surgery_salvage.py` added).

**Owed on hardware** (none of it ran on a robot): BC-2 (F2's join on a V1 and an OMX), F9's rail message (review D, H-D1), rig gate H1 (a hard end in a resumed session, `wsl --shutdown` and a Pi power pull), the checkpoint's cost on a Pi's SD card, rig gate G4 / HC-8 (dim light on the Pi), the 4-tick tolerance (a choice, not a measurement), and the Windows camera reopen on a real camera.

**Teacher note** (German):

**Aufnahmen überstehen einen harten Abbruch.** Fällt der Strom aus oder wird der Rechner hart beendet, geht nur die Episode verloren, die gerade aufgenommen wurde; alle gespeicherten Episoden bleiben erhalten. Einen Datensatz, den ein früherer Abbruch beschädigt hat, stellt „Reparieren“ im Reiter „Daten“ wieder her. **Schritte automatisch.** Bleibt im Reiter „Training“ das Feld „Schritte“ leer, wählt EduBotics die Schrittzahl passend zu den Daten und zur reservierten Zeit. **Kameras.** Unter Windows wird eine Kamera, die keine Bilder mehr liefert, nach wenigen Sekunden von selbst neu geöffnet. Am Orange Pi laufen die Kameras mit fester Bildrate und 50-Hz-Flimmerfilter; in einem dunklen Raum wird das Bild dadurch dunkler, statt zu ruckeln. **Inferenz.** Der Arm folgt den Aktionen des Modells jetzt so, wie er bei der Aufnahme dem Leader-Arm gefolgt ist.

### 2026-12-11, F1 of the data-pipeline review (release 2.41.11): a recording survives a hard end, and a broken dataset can be repaired

**The finding (review D-1, owner decision OD-B1 (b) and (c)).** LeRobot 0.5.1 writes `info.json` and `stats.json` at every `save_episode`, but its data and episode-metadata ParquetWriters stay open across episodes and write their footers only on close. A hard end (power cut, `wsl --shutdown`, an OOM kill) therefore left footer-less files, and in a RESUMED session `info.json` already counted the new episodes: LeRobot could not load the dataset at all, the earlier sessions' finished episodes included, and the next Start of the task refused with the generic „Prüfe die Internetverbindung …“ (D-2). The streaming encoder's `tmp*` folders stayed in the dataset root (D-3). Reproduced first: the new smoke scenario `hard_kill_after_resume` (session 1 saves two episodes and finishes; session 2 resumes, saves two, is SIGKILLed mid-take) failed on the unchanged code with `marker_left=True strays_left=[two tmp folders] loaded=DatasetGenerationError integrity=SurgeryError: total_episodes`, and the third Start failed.

**The fix.**
- *Per-episode checkpoint* (`DataManager._checkpoint_dataset`): after every committed episode the session continues after, LeRobot's public `finalize()` and then `LeRobotDatasetWrapper.reopen()` — LeRobot's public `resume()` with the session's own write settings (h264 streaming, the encoder queue size; LeRobot's `resume()` alone would switch to libsvtav1 without streaming). It runs in the save-completion step, which records no frame; the count the collision trip makes in the save window (Q7) defers it to the next record step or the resync (`_checkpoint_pending`). No private LeRobot symbol (Rule §5). After the fix the scenario reads `loaded={'episodes': 4, 'frames': 120} integrity=ok resumed=True strays_after=[] marker_after=False`, and the next session adds a fifth episode.
- *The crash marker's new meaning*: „the take that was running is lost“, judged by `v3_surgery.integrity` at the next Start (intact: the marker goes; broken: `DATASET_INTERRUPTED_DE`, pointing to „Reparieren“), at the node's boot (the Daten service runs the edit worker's `repair` mode with `rebuild=False` under an edit lease) and by „Reparieren“. The sidecar's `dataset_state` is unchanged (a marker is still `in_session`): the sidecar imports no LeRobot and must not read a dataset a recording may hold. The boot notice now reads the markers when a browser subscribes and names only those still there.
- *„Reparieren“* (Daten action `repair`, edit-class, only for a crashed card without a live session): `v3_surgery.salvage` keeps the episodes of every readable episode file, which must be the prefix `0..K-1`, and the lossless engine rebuilds them (`assemble` + `verify`, swapped in like a delete); an intact dataset only loses its marker and temp folders. Proven with the real writer in the image (`test_v3_surgery_salvage.py`: a hard-killed resumed session with 2 and with 12 lost episodes, the second leaving a flushed episode file without its footer; the kept episodes' identities bit-equal) and in `daten_smoke.py` (`repair`: the P1 full check, 374 frames pixel-equal, and the rebuilt dataset records on). Planted bug: a salvage that does not skip unreadable files fails both.
- *D-2*: a resume that raises says the dataset cannot be opened (`DATASET_UNREADABLE_DE`). *D-3*: the encoder's temp folders (exactly `tmp` + 8 mkdtemp characters, only `*_streaming.mp4` inside) are removed by a Start that goes on, by the boot judgement of an intact dataset and by „Reparieren“.

**What it costs** (2026-12-11, arm64 server image 2.41.2 with the package mounted, an Apple M5 Pro under load average 70–140 from other jobs, so every figure is an upper bound): 60 episodes of 1 s, two cameras at 640 × 480 — save median 673 → 378 ms (no more re-mux of a growing video file), checkpoint median 396 ms (first 298, p90 675, max 1184, the last ten 721), 7 → 243 files, 240.25 → 243.26 MB, the HF `datasets` cache +7.5 MB, the integrity gate 0.84 → 2.22 s. The reopen's time is > 98 % LeRobot's `load_episodes` and grows with the episode count: grown episode by episode, the checkpoint at N episodes took 0.17 / 0.40 / 0.79 / 1.58 / 2.53 / 2.81 s at N = 10 / 30 / 60 / 100 / 150 / 200 (load average 130–160), while the same reopen without a new file set (a cache hit) took 55–86 ms: the cost is the HF `datasets` reader writing a new Arrow copy of the episode table, and those copies stay in the cache (1.5 KB × N², 63 MB at 205 episodes, 823 files in the dataset). Open in `docs/KNOWN-ISSUES.md` (M2's entry) with its trigger.

**Hardware only** (rig gate H1): `wsl --shutdown` mid-take after a resume on a Windows PC, a power pull on a Pi.

### 2026-12-06, release 2.41.9: the security round, the Startseite hero camera, every camera picture read by a stream reader that reconnects

**What 2.41.9 is** (owner decisions 2026-12-06, after 2.41.8 went live): one more release from `main` BEFORE `release/2.41` is cut, so the security round and the camera fixes reach both the school line and `main` at once; `release/2.41` is then cut from `v2.41.9` (the camera fixes were to go onto `release/2.41` after the cut, OQ-C7; moved here). The eight stale pull requests (#9, #24, #28, #47, Dependabot #51–#54) were closed and Dependabot security updates switched on.

**The security round.** 85 Dependabot alerts were open, none a pressing hole by reading. Moved: the cloud API's `cryptography` 49.0.0 → 50.0.2 (a PKCS#7 EnvelopedData Bleichenbacher oracle; the API decrypts no PKCS#7) and `python-dotenv` 1.1.0 → 1.2.4 (`set_key` symlink following; the API only loads), with ci.yml's pins; `uv` 0.11.32 → 0.13.13 (critical: a CA store trusting a compromised intermediate; uv compiles the hash locks) — the locks regenerated, `python_locks.sh check` green; the web app's lock refreshed by `npm audit fix` within its ranges (30 audit findings → 8, none critical, `package.json` unchanged: `@xmldom/xmldom`, `lodash`, `engine.io`, `socket.io-parser`, and the build tools `vite` 8.0 → 8.4, `vitest`, `postcss`). Kept on purpose: `wheel` 0.45.1 in the GUI build backend (its alert is a path traversal in `wheel unpack`, which the build never runs; 0.46 drops the `bdist_wheel` the runner's setuptools 65.5 needs) and the robot image's own `cryptography` 49.0.0 (the robot touches no PKCS#7; pinned by `test_cloud_inference_dockerfile`). Left, development tooling only: eslint's chain (needs eslint 10), `picomatch`, `sucrase`.

**The Startseite hero streamed nothing** (spec C's verification M17): `streamUrlFor` URL-encoded the topic, and web_video_server 3.1.0 never decodes its query („Invalid topic name … %2F…"). The topic goes in raw (`streamUrl.test.js` guards every builder).

**Reproduced with the real images before the fix** (2026-12-06, Docker on Apple Silicon, `physical-ai-server-opi:2.41.8` digest `sha256:19872e49…` and `:2.41.6`, web_video_server 3.1.0): the 2.41.6 node published the Kamera-Tafel preview BEST_EFFORT and web_video_server delivered 0 frames (its log: „offering incompatible QoS"), the 2.41.8 node RELIABLE and 25 frames in 6 s into a real Chromium; an encoded topic delivered nothing, a raw one 60 frames in 6 s; web_video_server killed mid-stream (SIGSEGV, respawned after 2 s) left a Chromium `<img>` frozen on its last frame with no error, the same URL sent no new request, only a new URL reconnected. Also seen: web_video_server 3.1.0 accepts `&qos_profile=sensor_data`, which would let a best-effort topic through (not used: every picture publisher is RELIABLE and guarded). The independent review of the reader (pass, four minor findings fixed) ran the production reader in a real headless Chromium against a stream it ended, stalled and restarted, and fuzzed the parser (400 random streams, chunk sizes 1 B–100 kB, byte-exact).

**Teacher note** (German):

**Kamerabilder verbinden sich selbst neu.** Bleibt ein Kamerabild stehen, verbindet sich die Seite nach wenigen Sekunden von selbst neu – ein Wechsel auf einen anderen Reiter ist nicht mehr nötig. Auf der Startseite zeigt die Ansicht „Kamera“ wieder das Live-Bild.

**The report.** The owner (November 2026): a camera picture on a page stops updating and comes back only after a switch to another tab and back (`docs/KNOWN-ISSUES.md`).

**The investigation (2026-12-06).** Every camera picture on the page was an `<img src>` pointing at web_video_server's MJPEG stream (`multipart/x-mixed-replace`) through nginx's `location = /video/stream`. Measured in Chromium 151: such an `<img>` fires one `load` for the first frame and NO `error` when the stream ends cleanly, is reset, or stays open but silent; it keeps the last frame, and setting the same URL again does not reconnect (the image is reused). web_video_server can crash (the bringup launch respawns it after 2 s, and its comment records an observed SIGSEGV), which ends every stream at once; no view had a way back: `ImageGridCell` only reported `onerror`, `CameraFeedOverlay` reloaded only when its ROS topic went quiet (F24/F25), `usePreviewStream` retried only after `onerror`. A tab switch remounted the view and built a new URL with a new `t=`, the only recovery, exactly what the owner saw.

**The fix (owner decision 2026-12-06: „Stream reader").** `utils/mjpegStream.js` (pure): a multipart parser fed `Uint8Array` chunks that reads each part by its `Content-Length` (web_video_server's `sendPartHeader` always sends it), checks that the next delimiter follows, resyncs to the next delimiter after anything it cannot read (garbage, a lying length, a garbled header block), falls back to the delimiter when a part names no length, learns the boundary from the stream when the Content-Type names none, holds at most 8 MiB and never throws; the reconnect policy (`RECONNECT_DELAYS_MS` 0.5, 1, 2, 5, 10, 15 s, the last repeating, reset by a frame; `FIRST_FRAME_TIMEOUT_MS` 8 s; `FRAME_STALL_MS` 4 s; `RECONNECT_NOTICE_MS` 2 s); the per-attempt token `t=<ms>-<attempt>`; and `videoStreamUrl`, now the one builder of a stream URL. `hooks/useMjpegStream.js`: one `fetch` at a time (`AbortController`, same-origin default credentials so the Pi's robot-login cookie goes along), each frame into the existing `<img>` as a blob URL through the ref and never through React state, the previous blob URL revoked once the new one has loaded; reconnects on a stream that ends, a network error, a non-2xx answer (a 401 first tells `features/piAuth::noteUnauthorized`), no first frame, a stall; disconnects while the tab is hidden and connects again when it shows; answers `{status, lost, reconnect}`, set in state only on a change. All four views use it: `ImageGridCell` (its `onStreamError` now means „lost for 2 s", reported once, and the new `onStreamRecovered` its return, which `CameraTiles` uses to drop the fallback again; the 300 ms stagger of the side cells kept as the reader's `startDelayMs`), `CameraFeedOverlay` (the size read from every frame's `load`, written to state only on a change; F25 calls `reconnect()`; „Kamera-Stream nicht erreichbar … neu laden" replaced by „Kamerabild wird neu verbunden …"), `RobotHero` (its chip is green only while frames arrive and says the reconnect sentence while it reconnects), `usePreviewStream` (`PREVIEW_STALL_MS` 10 s; its own 3 s retry and `PICTURE_RETRY_MS` gone; the picture stays mounted under the sentence). `index.css` hides a reader's `<img data-stream>` until its first frame; `ImageGrid`'s dead unmount sweep (`img[src*="/stream"]`) is gone. `hooks/__tests__/mjpegStreamFence.test.js` (espree) keeps every view on the reader.

**The Startseite's camera topics (the coordinator's addition, same change).** `RobotHero` read `state.ros.imageTopicList`, which only the Aufnahme / Inferenz grid (`ImageGrid.js`) writes, so on a fresh session the hero's „Kamera" key stayed disabled („Keine Kamera erkannt") until the student had opened one of those pages; `HealthCard` already asked the robot itself for exactly that reason. `hooks/useRobotImageTopics.js` now asks ONCE per connection for the whole page (HomePage owns it) and hands the same answer to the Health-Check's „Kameras" row and the hero: `null` until a successful answer, never dispatched into Redux. `HomePage.test.js` proves a fresh Startseite offers the camera once the robot answers with a scene topic (it failed on the old code) and that the page asks once.

**The review's four findings (PASS WITH FINDINGS, no blocker, fixed in a second commit).** (1) The docs said EVERY camera picture is read; the Pi System tab's setup preview (the pi-agent's MJPEG, `SystemPage.js`) is still an `<img src>` — the docs now name it as the one exception (its code unchanged: the agent holds its lifecycle lock across the preview's device handoff), and the nginx comments that said the app reads `/video/stream` as `<img src>` now say a same-origin `fetch()` (their reasoning holds: a same-origin GET sends no Origin either). (2) While the robot solves the Kamera-Tafel photos, the state keeps `handheld.preview` with no frames, so after 10 s + 2 s the picture read „Das Kamerabild kommt gerade nicht an." though nothing was wrong: the page now derives `captureComplete` (no spot left open; `next === null` from a 2.41.4–2.41.6 robot) and pauses the reader (`paused`: no connection, the last frame kept, no notice) — page-side, so the robot and the lockstep tests are untouched. (3) The hero titled „not answered yet" as „Keine Kamera erkannt", and a failed topic ask was never retried until the next connection: `useRobotImageTopics` answers `{topics, searching}` and retries a failed ask after 2 s and 5 s (a successful one never), the key says „Kamera wird gesucht …" meanwhile. The extra render this added exposed a latent HealthCard defect: its calibration effect was keyed on the caller's identity, so a re-render while the ask was in flight cancelled it and the guard never asked again (the „Alles bereit" test went red); both cards now read their caller through a ref. (4) After a long outage the backoff sat at 15 s with nothing to reset it: a new `sourceLive` option gives a lost picture a fresh backoff (connected at once) while the page knows the source is alive — at the earliest `SOURCE_LIVE_RETRY_MS` (5 s) after its failure sequence began or its last fresh backoff, then every 5 s; the re-check's two findings (the repeat had no test with teeth, and a flapping `sourceLive` reset the backoff at every false→true flip: 30 requests / 30 s flapping every 2 s, 44 flapping every 1 s) made the reader own that timing, so ANY pattern stays at four requests per 5 s at most, proven by a steady and a flapping (1 s, 2 s) test — the Roboter-Studio feed from its F24 ROS ping, the Aufnahme tiles from `/edubotics/signal_status` (`ok`/`slow`); the Inferenz grid has no such signal and keeps the plain backoff.

**Tests and measurements.** New: `utils/__tests__/mjpegStream.test.js` (20: frames byte for byte at every split, headers split, garbage, lying lengths, the buffer bound, the policy, the token, the URL), `hooks/__tests__/useMjpegStream.test.jsx` (21, a hand-fed `ReadableStream` behind a fake `fetch` and fake timers: end, break, stall, first frame, hang, 401, 502, the backoff order and its reset, never two connections, hidden/visible, unmount revokes every blob URL, no re-render per frame — mutation-checked: removing the watchdog, the 401 note, the hidden disconnect, the prune or the reconnect on end, or adding a render per frame, each turns tests red), the fence (7), and the updated view tests. Whole suite 6115 passed + 2 expected fail; ESLint clean; `npm run build` green. The parser costs about 12–19 µs per 60 KB part in Node 26 on an Apple M-series host (16 KiB and 64 KiB reads, ≈ 4–5 GB/s); the browser's blob creation and JPEG decode were not measured. What stays unproven is in `docs/KNOWN-ISSUES.md`.

### 2026-12-06, release 2.41.8: „Kamera mit der Tafel vermessen“ — the Kamera-Tafel resting on the table

**The release vehicle** (owner decision 2026-12-06, the redesign's D3): the live-picture fix this branch first carried shipped alone as 2.41.7, from `main`; this release is the redesign, rebased onto it (the two fix commits dropped out as already applied). **2.41.7 is tagged and released but never advertised** (owner 2026-12-06: „Straight to 2.41.8“, so the schools download one update, not two within a day): W6 goes from 2.41.6 straight to 2.41.8, which carries the fix too; the owner's robot check of the live picture and RG-2H are confirmed later. `release/2.41` is cut from `v2.41.8`. **The independent review (2026-12-06, after the two verifier rounds): pass, three minor findings, fixed before the release** — m1 a `needs_more` resume whose capture restart raised left the step claimed and the camera held until a node restart (the run now counts as resumed only once its capture runs again); m2 a second „Abbrechen“ during the cancelled step's solve read „schon zu Ende“ (it gives the cancel's answer again); m3 a failure sentence (solve failure, a solve that raised, too few photos) reached the Protokoll before the last state was decided, so a cancel in between left it there (`_set_final_state` now says whether it wrote, and the sentence is logged only then). Each fix has a test that fails on the code before it.

**Why.** The owner: students did not know how or where to hold the board, the robot kept saying „ruhig halten", and the step was not reliable. The analysis (2026-12-02, re-checked 2026-12-06) named seven causes: R1 a six-degree-of-freedom task without a reference (12 image areas, 4 tilts, 2 photos ≤ 0.35 m from the lens with the board 20–30 cm above the table, 2 far; some areas behind the robot base); R2 the camera looks from behind the robot, so for a student in front the picture is turned 180° (the first real try took exactly the mirrored tilts); R3 „ruhig" up to three times (the headline, the hint that REPLACED the where-to-go hint once two looks were steady, „Verwackelt …"); R4 a mid-air board had to stay under 50 px/s for 0.5 s and the photo was the last look alone; R5 the 2.41.4 simulation's student was an oracle (it placed the board by camera pixels), so it passed 100 % while the owner's real run looked stuck; R6 `classroom_kit/kamera_tafel.pdf` reached no school (private repository, in no image or installer); R7 2.41.6 (f7237491) shipped without `58c946b3`, so every robot shows a black live picture, while that commit's own changelog and KNOWN-ISSUES text claimed „2.41.6" (reworded in this branch's first commit).

**The design.** The board never leaves the table. The robot shows 8 resting spots (pinned in `handheld.SPOTS`, with 4 reserves): on each side of the robot one flat, then three standing on the long edge, leaning back, printed side to the camera, turned three ways. The live picture is turned to the student's view (one key turns it back) with a glowing frame where the board belongs (the ghost: the sheet's corners through the contract camera); the tags are outlined orange while seen and green while the board lies in place (ray ≤ 5°, normal ≤ 15° against the spot in the contract camera; the print scale is invisible to it). When a green board has rested for three looks over 0.4 s (≤ 8 px/s), the robot takes the photo itself — each corner's median over those looks —, says „Foto k von 8 – gut!" and shows the next spot. A spot the arm hides (a 35 mm capsule, judged once from the measured joints) is replaced by a reserve on its side; any spot can be skipped (step `handheld_skip_spot`). Six photos, four of them standing, are enough (D7). No sentence says „ruhig". The solve gives every photo its own bow (found after the build, below); its gates, the result file and everything downstream are 2.41.4's. Owner decisions (defaults built): D1 board only (the clip-on plate's tags alone give the hint `plate_seen`), D2 foam board recommended in the kit README only, D3 the release vehicle is the owner's (recommended: ship `58c946b3` alone first), D4 the per-photo gate stays 0.5 px, D5 the step's name „Kamera mit der Tafel vermessen" everywhere, D6 the plan within 50 cm beside the robot, 30 cm behind and 50 cm in front, D7 six photos with four standing, D8 the PDF's two text lines regenerated (geometry and contract hash unchanged) and the print served by the page.

**How the plan was chosen** (the architect's probes, spec §5.2 and §11): 1540 candidates screened for both arms (all 24 tags in the picture with 30 px to spare and none hidden by the arm at HOME, ≥ 20 at the observation pose, 2 cm from every tower box, out of the base, 7 cm from the arm, 95 % of 40 placements off by ±3 cm / ±8° still showing 20 tags); 700 passed visibility and clearance, 259 were also robust and inside D6; then greedily two flat spots within 0.42 m of the camera's foot (a far flat board read 0.35–0.49 px, systematically) and six standing ones for the image areas and the spread of the normals. A ninth spot behind the base did not help.

**Reproduced on the build's code** (2026-12-06; the probes call the production solve, which then shared one bow over all photos, and their board is rigid; the probes rerun against this branch, and once more with their `pose_of` replaced by the production `handheld.spot_pose`: every number unchanged, every log byte-identical to the spec's `final/`): exact tag counts and clearances — every spot 24 tags at HOME, 24 at the observation pose except P2 on the V1 with 20, clearance from the arm ≥ 6.7 cm; simulated kits (40 kit cameras, the student placing each spot ±4 cm / ±10° until the match accepts, resting hands, the median photo) — real camera V1 |Δf| med 0.09 / p90 0.17 / max 0.29 %, lens p95 over the image med 0.98 / p90 1.97 / max 3.08 px, OMX 0.10 / 0.15 / 0.29 % and 1.13 / 1.97 / 3.00 px; hard camera (2.5 Hz, 66 ms) max 0.32 % / 3.61 px; two spots swapped for reserves max 0.39 % / 4.22 px; a warped print max 0.38 % / 3.37 px; printed at 90 % max 0.55 % / 5.16 px; fewer photos: any 6 max 0.31 % / 3.84 px, any 5 0.50 % / 5.24 px, the 6 standing 0.42 % / 4.47 px, 4 standing 0.55 % / 5.63 px, 2 flat + 3 standing 0.60 % / 4.80 px — every kit through every gate in every case; rendered frames read by the production detector (10 kit cameras) |Δf| med 0.08 / max 0.28 %, lens p95 med 1.33 / max 2.52 px, the photos' own fits 0.11–0.33 px; the rest rule: a flat board and a standing one held by a finger pass every window, a whole hand 71–72 %, a board slid at 20 mm/s none.

**The production-faithful student** (`test/handheld_sim.py::table_session`, new; non-oracle: it knows the spot table and reacts to the robot's match, places with ±4 cm / ±10°, the real `Capture` with its rest rule and median photo, the arm at HOME hiding what it hides, the solve with its drops and resumes; its board may change shape at every placement): with the build's shared bow, 40 kit cameras per arm all passed every gate, V1 |Δf| med 0.08 / max 0.47 %, lens p95 med 1.19 / p90 1.94 / max 4.06 px (kit 705). With the per-photo bow (below), 80 sessions per case: a rigid board |Δf| med 0.13 / p90 0.26 / max 0.51 %, lens p95 med 1.45 / p90 2.77 / max 3.99 px; sagging 2 mm when standing 0.44 % / 4.13 px; curling ±3 mm per placement 0.34 % / 2.61 px; the Pi's camera 0.55 % / 5.68 px; warped 3 mm 0.43 % / 5.16 px; at 90 % 0.44 % / 4.65 px — every session through every gate. The rendered table plan through the production detector (`test_the_rendered_table_plan_measures_the_lens`, kit ('v1', 3)): 11 frames for 8 photos, fits 0.12–0.16 px, |Δf| 0.17 %, lens p95 2.36 px (1.44 px with the shared bow).

**What the build found, and the fix after it.** The build left four tests red under the spec's stop rule (nothing loosened): the plate set's 2.5 px bound (it held for one noise draw), two drop-path tests whose frozen 15-photo sets stay `enough` after three drops, and kit 705 at 4.06 px against 4.0. Following them showed a real defect the spec's evidence had missed, because every probe and the table student used a rigid board: the solve shared ONE bow over all photos, while the board lies at two spots and stands at six. Simulated with the table student: a board flat when it lies but sagging 1 mm when it stands put 11 of 32 sessions beyond |Δf| 0.6 % or 4 px, 2 mm 31 of 32 (p95 typically 7 px, f up to 1.8 %), a sheet curling ±2–3 mm differently at every placement up to 33 px and 4.7 % — every gate passed, every lens accepted. The shared RMS barely moved (0.16 → 0.18 px at 1 mm) and the photos' own bows overlapped between good and bad sets, so no gate could tell them apart. Compared on the same 32 kit cameras: one bow per photo, one bow per spot kind (lying / standing), and the shared bow. Only the per-photo bow survived every case (the per-kind bow failed a sheet curling differently each time: 10 of 32 beyond); it costs a rigid board 1.21 → 1.45 px (median p95) and D7's six-photo floor 1.37 → 1.78 px, f worst 0.66 → 0.70 %. `handheld._solve_once` now carries `_N_PER_PHOTO` = 9 parameters per photo (pose and bow; a plate photo's bow fixed) beside the lens and the shared anisotropy, and returns `_Solved`; `Result.bow_m` is the largest photo's bow. Tests: `test_a_board_whose_shape_changes_between_spots_still_measures_the_lens` (sagging 2 mm, curling 3 mm; both arms; fails on the shared bow), `test_a_board_that_bends_differently_in_every_photo_still_measures_the_lens` (fails on the shared bow), `test_photos_out_of_line_on_the_last_try_blame_the_board_but_never_the_plate` (the wording through the drop path), `test_the_fewest_photos_still_measure_the_lens` (D7's floor, six photos with the two flat ones), `test_the_solve_still_takes_photos_of_the_plate` (bounds from 32 noise draws: the plate is no longer photographed, D1); `table_session` takes a board drawn per placement.

**The mutations of spec 9.5** (each applied once in a separate copy of WP-4's commit, the six calibration test files run with `EDUBOTICS_REQUIRE_PUPIL=1`, reverted; the four known-red tests above left out of the count): (1) `SPOT_RAY_TOL_DEG = 50` — `test_a_board_within_the_tolerances…` (both arms), `test_a_photo_out_of_place_is_never_taken` (close, off), `test_the_picture_is_green_only_in_place`, `test_the_hints`, `test_the_numbers`; (2) the photo the last look — `test_the_photo_is_the_median_of_the_three_looks`, the then four-standing-photos test (both arms; since replaced by `test_the_fewest_photos_still_measure_the_lens`); (3) `active_plan` ignoring the joints — `test_the_plan_takes_a_reserve_for_a_spot_the_arm_hides` (4 cases), `test_the_handheld_step_refuses_when_the_arm_hides_too_many_spots` (both arms); (4) the skip taking the other side's reserve first — `test_skip_marks_the_spot_and_takes_a_reserve_on_the_same_side` and four more capture tests; (5) „Bitte ruhig halten …" as the in-place hint — `test_no_hint_tells_the_student_to_hold_still`, `test_the_hints`, `test_every_constant_follows_the_german_lint_rules`; (6) `render` ignoring `matched` — `test_matched_tags_are_green_and_seen_tags_orange` and the older outline test; (7) `VIEW_ROTATION_DEG = 0` — `test_the_numbers`, the progress test; (8) `enough` without the standing rule — `test_enough_needs_six_photos_four_of_them_standing`; (9) the flat spot's normal flipped — `test_the_spot_poses` (both arms) and the rendered-plan test, but NOT the geometric table student (spec 9.5 expected it to fail): it does not model which side of the board faces the camera, so a board seen from behind measures like one seen from the front; the rendered test is what catches a flipped board.

**The verification (2026-12-06, an independent verifier on the build, then the fixes).** It found, besides the board-shape defect above (which it measured independently: a ±2 mm curl or a 2 mm standing sag accepted with f off up to 1.6–2 %): „Platz k von n“ counted skipped spots (`k` was the spot's index in the plan, reserves and skips included: the last place read „Platz 9 von 8“) — now `Capture._place_number`, the places not skipped up to the current one; a capture look that passed its `closed` check just before the step ended could write `handheld_running` over the step's last state before the run was closed (rare, reproduced by forcing the interleaving) — now `_set_final_state` marks the run `final` in the lock hold that writes the last state (also a cancel), and `_set_handheld_running` checks and writes in one lock hold; a `needs_more` answered within the capture loop's 0.1 s sleep left the old loop running beside the new one (two detections at once, reproduced with a 60 ms solve) — now every loop carries a number (`_start_capture_loop`); and three changes no test caught: the clearance without the arm's 35 mm capsule (every spot's clearance now pinned to 0.2 mm, equal at 1 mm to the probes' independent `check_plan.py`), a photo from fewer than 8 tags common to its three looks (`test_a_photo_needs_eight_tags_seen_in_all_three_looks`), and a flat spot's normal flipped (spec 9.5, mutation 9: `handheld_sim.look` showed tags facing away from the camera; it now hides them, and the table-student tests assert no spot skipped — none of 1200 simulated sessions skipped one — so all eight of them catch it). The table-student bounds now sit above the measured distribution (200 kit cameras per arm: f worst 0.60 / 0.56 / 0.73 % and the image p95 worst 4.39 / 5.39 / 5.88 px for a rigid, a sagging and a curling board) — f ≤ 0.9 %, p95 ≤ 7 px per kit, the six kits' median ≤ 2.5 px — instead of on its tail (kit 705 had read 4.06 / 3.99 px against 4.0). Every new test fails on the code before its fix. **A second verification** (of the two fix commits) passed them — every earlier finding confirmed fixed by a mutation that undoes it — and found a cancel in the last milliseconds of the solve: between the solve's cancel check and the lens file's write it answered „nichts gespeichert“ while the file was written, and after the done state but before the run closed it overwrote „done“ with the state before the step. The solve now marks the run `final` under the lock before it writes the file, and a cancel once `final` is refused (`HANDHELD_ALREADY_ENDED_DE`, „Das Vermessen ist schon zu Ende – Abbrechen ändert nichts mehr.“); `test_a_cancel_once_the_result_is_being_written_is_refused` (fails on the code before), `test_a_cancel_just_before_the_step_ends_keeps_the_state_it_restored` (the `cancelled` guard of `_set_final_state`, which no test held), and `test_one_photo_bent_beyond_eight_millimetres_among_flat_ones_is_refused_as_not_flat` (a gate on the photos' mean bow passed every test). It also measured the per-photo bow's cost where conditions stack at the six-photo floor and a lens that changes between photos (both in `docs/KNOWN-ISSUES.md`), and judged the RMS-ratio gate not needed.

**Engineering notes.** The capture's end is decided once, under the service's lock, by whichever of the tick and the skip sees it first (`service._finish_capture_locked`; review finding F3: the skip arrives on the service thread while the tick detects outside the lock, and two solves would have dropped and resumed twice) — the race test sees two solves with the old tick logic. The spec's work packages were followed in order; WP-2 already had to follow the capture in `service.py` minimally (the plan's size instead of `PHOTOS_REQUIRED`, the photo and refusal log lines), since its own done-criterion runs the service tests of the same file, and WP-1 added `Photo.spot` and the spot labels with the geometry its tests need. `robotis_ai_setup/tests/test_calibration_state_lockstep.py` was red between the robot's text change (WP-2) and the page's (WP-4), as the package order implies. The full server suite found `handheld._SIGHT_SHORT_M` referenced by a test but asserted against no literal (`test_constant_pins.py`); it and `_SHEET_SAMPLES` are now pinned at the spec's values (1 cm, 7 × 9).

### 2026-12-06, release 2.41.7 (fixed 2026-12-02; not in 2.41.6, which was tagged at f7237491 without it): the hand lens step's live picture and its count after 15 photos

**What the first real try showed.** The owner ran „Kamera von Hand vermessen“ (2.41.4, the Kamera-Tafel) on the OMX kit under Windows and reported it stuck: the panel read „Foto 21 von 21“ and „Fotos: 21 von 15“, eleven of twelve areas ticked, „links tiefer“ and „oben tiefer“ ticked, „rechts tiefer“, „unten tiefer“ and „Nah: 0 von 2“ not, and the live picture was black (the grid and its ticks drawn over nothing).

**Root causes.** (1) The node created the preview publisher (`/edubotics/calibration_preview/compressed`) BEST_EFFORT; web_video_server subscribes RELIABLE-only in this build, and a RELIABLE subscription never matches a best-effort publisher, so the stream connected (no `onError`, no „Das Kamerabild kommt gerade nicht an.“) and never received a frame. `camera_ingest_node.py` had met exactly this rule before; the 2.41.4 unit test pinned the wrong value. (2) Nothing was stuck in the capture: after 15 photos a photo counts only when it fills a missing need, and four needs were missing. But the headline divided by `max(15, photos)` and the progress line by 15, so both read as finished. (3) Blind, the student could not aim: standing in front of the robot facing the tower, the camera's picture is turned by 180° for them, and the tilts taken were exactly the mirror of the ones asked for. The bottom-right area is the table behind the robot base on the side away from the tower (the contract camera projects its centre at about (−0.24, −0.25) m on the table; a board 20–25 cm above the table, about 18 cm behind the joint-1 axis and 10–13 cm to the robot's right, fills it in one photo: 25–49 corners in the area at 0.40–0.45 m, checked with `handheld.Capture`).

**The fix.** The preview publisher is RELIABLE, depth 1, KEEP_LAST (`physical_ai_server.py::_init_calibration_state`, pinned by `test_autocal_service.py`). From the 15th photo on no count is a goal: `texts_de.HANDHELD_RUNNING_ENOUGH_DE` („… 21 Fotos – das sind genug. Was noch fehlt, zeigen die Felder und Punkte ohne Haken …“), `HANDHELD_PHOTO_ENOUGH_DE` („Foto 21 – gut! …“) and the page's „Fotos: 21 – genug“, byte-equal on both sides (`test_calibration_state_lockstep.py`). The immediate workaround on a 2.41.4 robot: open `http://localhost/video/stream?type=ros_compressed&default_transport=compressed&topic=/studio/tower` in a second browser tab (the studio topic is published RELIABLE) and read the 4 × 3 areas off the full picture. Not changed: the picture's orientation (a 180° view for a student facing the tower would also turn every area and edge name the robot speaks; decided after RG-2H with the picture).

**Why it shipped alone, and the guard** (owner decision 2026-12-06, the Kamera-Tafel redesign's D3): the fix sat on a side branch while 2.41.6 was tagged, and reached `main` only inside the redesign's PR #80, which still waits for RG-2H. So 2.41.7 carries the fix alone, from `main`, and the redesign follows as 2.41.8; `release/2.41` is cut from `v2.41.8`. New with it: `robotis_ai_setup/tests/test_streamed_pictures_reliable.py` reads every `create_publisher` of a `CompressedImage` or `Image` in the server package and the arm container's scripts and requires a provably RELIABLE profile (an inline `QoSProfile`, a local one in the same function, or a bare depth); anything it cannot judge fails, and it refuses the exact line 2.41.4 shipped (proven on `main`'s `physical_ai_server.py` before the fix).

**Teacher note paragraph** (German; 2.41.7's note — written into the 2.41.6 note before that tag and moved here, because 2.41.6 was tagged without the fix):

**Kamera von Hand vermessen.** Das Live-Bild der Turm-Kamera erscheint jetzt (in 2.41.4 blieb es schwarz). Ab dem 15. Foto zählt die Anzeige nicht mehr bis zu einem Ziel: Sie zeigt nur noch, was fehlt – die Felder und Punkte ohne Haken.

### 2026-12-02, release 2.41.6: one observation rule for recording and inference, the record-rule stamp, the Windows capture clock, the 4:3 camera tiles

**The question.** Does the robot record what a trained model later sees when it runs? It did not quite. The recorder (round 5's `SlotSampler`) chose each image by the camera's phase and then took the arm at the image's own time `R`; inference took each source's newest message — and, for two cameras, the F65 pair picker walked back to an older pair whenever the two cameras' stamps did not meet within 15 ms. On the spec's simulated streams the recorded image was 13.3 ms fresher than what inference saw (W1 13.3 ms), a 25 Hz camera duplicated 16.6 % of the arm labels, and the picker handed inference an older frame on 72 % of calls (stamps 16.5 ms apart; 49 % with 15.625 ms stamps).

**The decisions** (`docs/plans/2026-11-30-dataset-fidelity/DECISIONS.md`): D1 one rule, LeRobot's (`observation_at`: each source's newest sample at or before the decision instant), at every slot of a recording and at every tick of inference, accepting the repeat/skip pairs the running robot also sees; D2 the leader stays the newest reading (no interpolation); D3 resuming across rules refused in German, like D58, one stamp per dataset; D4 `grid` the default only after the no-rig sensitivity test ran, `EDUBOTICS_RECORD_RULE=phase` the rollback; D5 inference and recording in one release, no inference switch (reversing C3); D6 ship from `main` as 2.41.6, cut `release/2.41` from `v2.41.6`; D7 the Windows capture clock stays; D8 WP-4 (teleop-like command timing) and the de-jittered variant out; D9 no stamp = `phase`, students and teachers told; D10 2.41.5 held, 2.41.6 carries Phase 0's safe part; D11 the real-rig take check on Windows only; D12 WP-3c may merge with WP-0 "not run"; D13 WP-0 may use the owner's and students' models under a privacy rule.

**The reviews.** REVIEW-CRITIC (round 1: the WP-4 model, the A/B design, the default before evidence), REVIEW-CRITIC-2 (the revision-3 proposal: B1 the stamp unbuildable inside one package, M1 the give-up threshold, M2–M5; G3+ need not gate) and REVIEW-FINAL-2.41.6 (the spec: no blocker; M1 a pre-merge smoke, M2 the version check, M3 the fake engine, M4 privacy; m1 the camera key's heavy-tail bias) are all folded into `SPEC-2.41.6.md` revision 3.

**The spec's probes** (§11, all on the real `capture_timeline.py` / `Communicator` / `ClockMap`): P1/P1c a stall of 250–400 ms loses 0, 0, 0, 50, 150 slots for both samplers, no take differing; P2 Δmean / W1 recording vs inference: `SlotSampler` +13.3 / 13.3 ms, `GridSampler` −0.2 / 0.8 ms (quantised stamps +19.0 vs +0.8; stamp noise 8 ms +36.6 vs +1.5; 25 Hz camera 16.64 % vs 0.00 % duplicated arm labels); P5 the picker 72.1 % / 48.9 % older frames, `observation_at(now)` = newest delivered on 42 440 of 42 440 calls; P6 the step must be `round(rate·T)`; P7 `ChunkEngine.load(dir, 'cpu')` loads a cuda-stamped model deterministically; P8 0/168 tiles 4:3 today (visible 10.7–93.6 %), 168/168 with the CSS; P9 a −0.2 s wall-clock step: 184.4 ms deviation, 6 frames stuck vs 0.0 ms with QPC; P12 9 477 decisions equal an independent reference; P13 0.055 ms per tick; P18 the pre-merge arm64 smoke on today's tree 14/14; P20 the heavy-tail bias +4.7 / +10.4 ms at 10 / 20 ms tails.

**What shipped** (nine work packages on `feat/2.41.6-observation-rule`, each test-first):
- **WP-0** the no-rig sensitivity test (`docs/plans/2026-11-30-dataset-fidelity/SENSITIVITY.md`): on the public `lerobot/act_aloha_sim_transfer_cube_human` (simulated ALOHA, 50 fps) a one-frame-older picture raises the R15 error by +0.000375 (CI +0.000123…+0.000628), 4.5 % of the median error — R1, and R3; two runs bit-identical; no student model qualified (none names a 40-hex `dataset.revision`).
- **WP-1** `gui/app/capture_clock.py`: every camera and phone stamp is QPC plus one epoch offset, taken before the resize.
- **WP-2** `Communicator.get_latest_data()` returns snapshots of each camera's newest frame; the pair picker is deleted.
- **WP-3a** `observation_at` and `GridSampler(SlotSampler)` (inherited schedule; `r = g`) as insertions only.
- **WP-3b** `record_rule.py`, the `grid` stamp `meta/edubotics_record_rule.json`, the German resume refusal after D14 and D58 and before D4, the Daten carry and the ninth merge check `record_rule` („Aufnahmeweise").
- **WP-3c** the per-START wiring, the `capture take` line's `"rule"` and `delay_ms`, `EDUBOTICS_RECORD_RULE=${EDUBOTICS_RECORD_RULE:-grid}` in three composes, the smoke scenarios `grid_rule_take` and `record_rule_resume_refused` (pre-merge arm64 run: 16/16 PASS).
- **WP-6** the 4:3 tiles, CSS only (harness: 168/168, 36/36, 56/56 3D tiles unchanged).
- **WP-V** 2.41.6; **WP-5** these documents.

**Teacher release note** (German; the owner pastes it into the GitHub release `v2.41.6` and sends it to the teachers; it ends with Phase 0's paragraph, because 2.41.5 never reached the schools, D10):

**EduBotics 2.41.6 – was sich für Ihre Klasse ändert**

**Aufnahme wie beim Ausführen.** Der Roboter nimmt Kamerabilder und Gelenkwerte jetzt nach derselben Regel auf, nach der ein trainiertes Modell sie beim Ausführen sieht (der Regel von LeRobot). Aufnahme und Ausführung passen dadurch zeitlich genauer zusammen.

**Bitte beachten: Alte Datensätze werden nicht weitergeführt.** Ein Datensatz, der vor Version 2.41.6 aufgenommen wurde, lässt sich nicht unter demselben Aufgabennamen weiter aufnehmen. Wer es versucht, bekommt eine Meldung und wählt einen neuen Aufgabennamen. Alte und neue Datensätze lassen sich im Tab „Daten“ auch nicht zusammenführen. Die alten Datensätze bleiben erhalten: Sie können weiter angesehen, hochgeladen und trainiert werden, und schon trainierte Modelle funktionieren weiter.

**Kleine Wiederholungen sind gewollt.** In neuen Aufnahmen wiederholt sich ab und zu ein Kamerabild, und ein anderes wird übersprungen (einige Prozent der Bilder). Genau so sieht das Modell die Bilder beim Ausführen; der Roboter warnt deshalb nicht davor.

**Das ganze Kamerabild.** Die Seiten „Aufnahme“ und „Inferenz“ zeigen jetzt das ganze aufgenommene Bild im Format 4:3 statt eines vergrößerten Ausschnitts.

**Sicherere Einrichtung unter Windows.** Die Einrichtung löscht die Festplatte der Roboter-Umgebung (WSL) nicht mehr ohne Rückfrage. Findet sie eine Festplatte, die einem anderen Windows-Konto gehört oder nicht sicher frei ist, oder eine eingetragene Umgebung ohne ihre Festplatte, bricht sie mit einer Erklärung ab, statt etwas zu löschen; dann hilft die IT.

### 2026-12-01, release 2.41.5: the WSL field fix, its safe part — nothing deletes a WSL disk (Phase 0)

**The bug.** On 2026-11-20 a school PC showed a registered EduBotics distro whose `ext4.vhdx` was gone. Every release before 2.41.5 imported the distro into the shared `%ProgramData%\EduBotics\wsl`, while a WSL registration belongs to one Windows account (`HKCU\...\Lxss`). When a second account ran the installer or the GUI's elevated finalize, `wsl --import` refused the folder (`Wsl/Service/RegisterDistro/ERROR_FILE_EXISTS`), and the importer's failure branch ran `Remove-Item <InstallRoot>\ext4.vhdx`. WSL's own source deletes a disk it created itself on a failed import, so that line never cleaned anything WSL had not already cleaned: it only ever deleted a pre-existing disk, the first account's datasets, recordings and calibration (spec A §0, probes P4, P13). No executed test could have caught it: the harness's mocks made the branch unreachable.

**What ships** (spec A, built test-first and verified on `feat/phase0-wsl-field-fix`; the safe part cherry-picked onto `feat/phase0-wsl-safe-part`):
- **A1, the importer never deletes a disk and refuses one it cannot prove free.** The default target is the importing account's own `%LOCALAPPDATA%\EduBotics\wsl`; a disk at the target is exit 13 with the owner's words; a WSL `ERROR_FILE_EXISTS` after the check is re-probed and refused the same way; the only `wsl --unregister` is `Invoke-GuardedUnregister`; a registered disk proven missing is exit 14; SYSTEM imports nothing; `EDUBOTICS_REPORT_*` lines. finalize passes 13 and 14 through with the import's words; preflight check 5 became an INFO line.
- **A5′, the uninstaller unregisters only a disk proven this account's** (`uninstall_unregister_distro.ps1`), and both consent boxes name the account.
- **A8, CI and the release pipeline serve `release/2.41`** (maintenance mode decided by git ancestry), with `ci.yml`'s zizmor `cache-poisoning` finding a documented ignore (owner, option A, 2026-11-30).
- **The verifier's F3** (an absent `VhdFileName` is WSL's default `ext4.vhdx`, in `Resolve-LxssDiskPath`: before it, a foreign disk could still be judged deletable) and **F6** (preflight check 5's two INFO lines no longer promise that the GUI sets up an environment).

**Parked, owner decision 2026-12-01 („Only the safe part ships. We will add everything else in a later follow-up.")**: A2 (finalize `-SkipDistroWork`), A3 (the GUI's own un-elevated import), A4 (the missing-disk repair, the `system.vhd` sentence) and the verifier's F1, F2 and the GUI half of F3 stay on `feat/phase0-wsl-field-fix` (pushed as `park/phase0-per-user-import`). Spike S0 on real Windows was not run: the owner chose the untested safe part over a test round, so nothing here ran on real Windows (`docs/KNOWN-ISSUES.md`).

**Release numbers** (`SPEC-DECISIONS.md` Q1-D): 2.41.4 shipped the Kamera-Tafel alone; Phase 0 is 2.41.5; the dataset-timing change follows as 2.41.6, and `release/2.41` is cut from `v2.41.6`. **2.41.5 was tagged but never released** (owner, 2026-12-02, decision D10 of `docs/plans/2026-11-30-dataset-fidelity/`): its release run was cancelled before any production step, and 2.41.6 carries Phase 0's safe part to the schools together with the dataset-timing change.

### 2026-11-30, toward 2.41.4: an arm check refused with the hand-measured lens is solved again with the lens free

The Kamera-Tafel's simulation found it (KNOWN-ISSUES, residual (b)): the arm check holds a pending handheld lens fixed (D89-1), and on 3–4 of 80 simulated kits that solve failed its `rms` or `joint` gate — on 3 of those 4 even with the TRUE lens's best Kannala–Brandt fit held, because the fixed model cannot carry the camera's decentering, which the arm check's own free lens absorbs. The panel then offered „Kamera von Hand vermessen" again: a loop. Owner decision 2026-11-30: after a refusal judged AFTER the solve (a gate or `guard_margin`), `service._solve` solves the same captured records and looks once more with `lens_prior=None` (`_judged`), writes a pass, uses the handheld lens up and logs `ARM_CHECK_LENS_FREED_DE`; the arm does not move again. The pre-solve refusals (`PRE_SOLVE_CODES`) are never retried, and when the free solve fails too the held refusal stands and the lens is kept. Probe on `_Env`'s kits: a held lens 5 % (V1) / 6–10 % (OMX) off in f is refused (`mat`, `rms`) and the free solve stores f within 0.25 % of the truth; up to 3 % off the held solve passes as before (stored as held). Tests: four in `test_autocal_handheld.py` (retry and pass, both fail, `guard_margin`, no retry before the solve); mutations — no retry, retrying pre-solve codes, the free result ignored, the Protokoll line dropped — all killed.

### 2026-11-29, toward 2.41.4: the hand-held lens step redesigned — the Kamera-Tafel, photos by themselves, a guided set, the live picture

**Why.** The owner tried „Kamera von Hand vermessen" (2.41.3, the lens a skip needs) and found it unusable. Four causes, read from the code: the capture asked a hand for the resting arm's stillness (three looks with every tag centre moving less than 0.4 px — a hand holding still drifts 10–40 px/s at 30–60 cm); the target was the 8 cm clip-on plate, whose 9 tags a holding hand covers (6 needed); the coverage rule was blind (18 views by the plate's centre in 9 of 12 cells, two size classes, nothing about tilt); and the panel showed no picture, so nobody could see what the robot saw.

**What was built.**
- **The Kamera-Tafel** (`scene_fixture.HANDHELD_BOARD`, BELOW the contract block, so `contract_hash()` and every stored calibration stay as they are): A4 landscape, 6 × 4 tag36h11 tags of 30 mm at a 40 mm pitch, ids 540–563 (reserved, in no group, so the mat check, the start gate and the object catalog never see it), one board for both arms; `tools/generate_kamera_tafel.py` → `classroom_kit/kamera_tafel.pdf` (German title and „Flach auf Pappe kleben · nur am weißen Rand halten · Druckgröße egal"); a test reads the PDF back with the real detector. The plate stays a fallback; each view keeps its own object points (a ragged solve).
- **Photos by themselves** (`handheld.Capture`): steady 0.5 s over three looks at ≤ 50 px/s, the last look's corners, checked on their own (free f, k1, k2, pose and bow; ≤ 0.5 px, else „Verwackelt"); a photo counts only when new, and after 15 only when it fills a need. The arm check's `still_between`, `CAPTURE_LOOKS` and `LOOK_STABLE_PX` are untouched (an AST test keeps the two captures apart).
- **The guided set**: corners in all 12 areas (16 each), two near and two far photos, and one tilted ≥ 20° toward each edge; the robot names the next need in ONE hint line (16 codes, `texts_de.HANDHELD_HINTS_DE`, the page's copy held equal) and solves by itself.
- **The solve**: six lens parameters, a pose per photo, a shared bow and print anisotropy for the board; up to three photos out of line dropped; a set left incomplete resumes the capture (at most twice); gates RMS ≤ 0.5 px, bow ≤ 8 mm, the arm check's lens gates; a quality word (sehr gut / gut / ausreichend by 0.25 / 0.35 px) or one reason (`rms`, `not_flat`, `lens`). The homographies are an einsum-formed 9 × 9 eigenproblem: LAPACK's SVD of the tall matrix woke OpenBLAS's thread pool on every look (measured 18 s of other threads' CPU for 1 s of the capture's own); the child-process thread-CPU test now covers the capture too.
- **The live picture** (`workflow/calibration_preview.py`, the node's `_publish_calibration_preview`): during the step only, at most 5 a second, the whole frame at 960 × 540 with the tags of THAT frame outlined, on `/edubotics/calibration_preview/compressed`, streamed by the page through the existing `/video/stream` (`ros_compressed`: the bytes pass through, so picture and outlines are one frame); the page draws the 12 areas, ticks and the next area from the state, and asks again 3 s after a picture that did not come. Measured: 1.4 ms and 28 kB per picture on this build machine (138 kB/s at 5 Hz); the look's own detection costs 46 ms.
- Downstream unchanged: `intrinsics_handheld.json` keeps `v: 1` and every key (new keys only), `handheld.read`, the skip and the arm check's `lens_prior` read it as before (a 2.41.3 reader test).

**Why these numbers** (the module docstring holds the derivation): 50 px/s is a holding hand's drift at the camera's distances with a factor of about 1.5; the photo's own 0.5 px passes every rendered still view (corners 0.08–0.35 px rms from the truth; in the rendered sessions, with the hand's drift, a photo's own fit reached 0.46 px — a thin margin, the first knob for RG-2H) and refuses a board moving 0.1–0.2 m/s within the exposure (0.5–2.3 px); the four tilts are what separates f from the distance (an idealised set of near-fronto-parallel photos left f off by 12 px median, 56 px = 5 % at worst, on 16 kit cameras; with the tilts 0.3 / 1.0 px); 15 photos, because 25 bought nothing in the median on cameras with decentering (lens p95 1.07 → 1.08 px median, 3.06 → 2.04 worst, on 12 kits; without decentering 0.58 → 0.28): the model, not the photo count, limits the lens, and ten more photos cost a student about 30 s; `RMS_MAX_PX` stays 0.5: the simulated sets solve to 0.14–0.17 px (corner level / rendered), and a set above 0.5 px whose photos each passed means the board changed shape between photos (`not_flat`; on the rigid plate alone `rms`).

**Simulation** (`test/handheld_sim.py`: the kit cameras of `autocal_sim` with their decentering, a hand that drifts and trembles, a student who follows the hints nine times in ten, a thumb on a tag now and then; `test/handheld_render.py`: frames rendered from the generator's raster with motion blur, rolling shutter, a bowed card, thumbs and JPEG, read by `Perception` through `service.detect_tags`). Corner level, 40 kit cameras (seeds 7 and 8, 20 trials each; the session does not depend on the arm, the skip path downstream does): every session solved at the first try, 15 photos, 46 s of looks median (p90 50, max 51), 229 looks, 1 photo in 600 refused as blurred; RMS 0.143 px median; the lens over the whole image p95 median 1.23 px, p90 2.28, worst 3.06 (today's plate method on the same cameras, with ideally still views: 1.47 / 2.78 / 4.38 px; the arm check's own lens over the WHOLE image 6.3–7.2 px median — it sees only its target's region; the true lens's best Kannala–Brandt fit 0.40 px, decentering it cannot hold); paired, the new lens is better on 26 of 40. The shipped skip path with it (`camera_only.run`, a later `mat_check.run`, 30 grasps): grasp p95 per kit median 6.2 mm (V1) / 6.6 mm (OMX), p90 10.2 / 10.5, worst 13.5 / 11.8 — the same as with the plate's lens (6.3 / 6.5) and the true lens (6.1 / 6.5): the skip's cost is the arm, not the lens. Variants on 40 V1 kits, every session solved: printed at 85 % / 115 % lens p95 median 1.23 / 0.83 px; 0.4 % anisotropic 1.02; bowed 3 mm 1.12 (bow found 3.1 mm); a clumsy hand 1.29; 2.5 looks a second (a Pi) 0.96, 52 s median. Rendered: 20 kit cameras (seed 7, trials 0–19; the OMX skip path on the first 10), every frame drawn and read by the production detector: every session solved at the first try, 15 photos, 44 s of looks median (max 50), no photo refused as blurred, a photo's own fit 0.18 px median (0.46 worst), the set's RMS 0.169 px median, the lens p95 median 1.45 px, p90 2.76, worst 3.98 (the corner-level model on the same 20 cameras 1.23 px); the skip and every later mat check passed on all 30; grasp p95 per kit median 7.3 mm on these 20 V1 kits — with the plate's lens and with the true lens on them 7.3 mm too — and 8.2 mm on the 10 OMX.

**What the simulation found that is not new.** One kit of 80 read `tower_displaced` at the next mat check with the new lens (10.03 mm against the 10 mm bound; 9.86 with the plate's lens, 9.11 with the true lens). The arm check with a hand-held lens held fixed (2.41.3's `lens_prior`) fails its `rms` or `joint` gate on 3 of 80 kits with the new lens, 4 of 80 with the plate's, and on 3 of those 4 also with the true lens's best fit held fixed: decentering the fixed model cannot hold (`docs/KNOWN-ISSUES.md`).

**Verification.** Mutation checks, each restored after its run: the tilt, area and distance needs, the other arm's plate, the border margin, the steadiness rate, span and comparison, the photo's own gate, the newness rule, the „unneeded" rule, the photo hint, the SVD homography (the BLAS test), the resume bound, a cancel during the solve, the preview's frame pairing (survived the first test, whose board stood still; a moving-board test now kills it), the preview rate, the no-picture and image-size faults, the outline placement, the board ids overlapping a target, the plate-only failure reason, and one hint sentence changed on one side only (Python and JS): all killed. React: the preview topic, the next-area mark, the area tick, the live region, the picture retry: all killed. Found and fixed during the verification: a failed preview publisher took the state topic's boot log with it (its own `try` now), a picture that did not come stayed broken for the whole step (a 3 s retry), and a plate-only set that did not fit read „Kamera-Tafel nicht flach" (now „unscharf").

**Not on hardware.** RG-2H in `docs/KNOWN-ISSUES.md`: a real hand, the tower camera's depth of field for the near photos, students reading „tiefer"/„höher", the Pi's look rate and the live picture there.

### 2026-11-29, release 2.41.3: the arm check can be skipped — the camera measured alone, the arm not

**Why.** The owner asked for the calibration step in which the arm moves on its own (the arm check) to be skippable, with its risks known, and released to everyone. No kit has run the arm check on hardware yet (RG-10), and without it Roboter Studio on a real robot stays locked behind `needs_arm_check`.

**What a skip can keep.** The arm check measures three things in one solve: the camera (lens and pose), the arm (d2–d4, five axis tilts, droop) and the kit's placement against the arm (mat pose and slope, tower pose). Without the arm's motion only the camera can be measured. The design already had an uncalibrated mode for everything else — the arm model before an arm check (nominal kinematics + `LIFT_M`), the tower guard before a kit's first arm check (contract place, `TOWER_RESIDUAL_UNCALIBRATED_M`, the design droop envelope), the trim (off) — so the skip writes a SEPARATE record (`camera_only.json`) that `Store.read` never answers, and only the mat check and the start gate read the new `Store.read_baseline`. Writing a nominal `arm_check.json` instead was rejected: the guard would have read it as calibrated and judged with the 13 / 10 mm residual.

**Why a measured lens is required (probe, `autocal_sim`, 60 kits per arm, seed 7).** Three variants on the same kits: (A) today's arm check; (B) the lens and pose fitted from the mat alone (the arm check's own model with no target poses, the lens on its priors); (C) the nominal lens and the contract camera with the mat check's 6-parameter PnP. C fails the mat check on most kits (V1: 27 `tower_displaced`, 14 `inconsistent`, 8 `fixture_changed`, 5 `mat_not_flat`, 6 ok). B passes the mat's RMS (0.13 px) but gets f wrong by up to 80 px, which puts the lens up to 48 mm off along and 17 mm across the axis: its own tower gates refused 8 of 60 V1 kits and the later mat checks 9 of 60 for no reason, and a lean present at the skip would be invisible. With the handheld lens held fixed (the real handheld capture + solve on each kit's lens) every skip gate and every later mat check passed on all 120 kits, the lens across ≤ 7.8 mm and along ≤ 4.8 mm. The grasp error was the same for B and the handheld variant (median p95 7.1 mm on the V1): it is set by the unmeasured arm and the anchor, not by the lens. Decomposed: the skip's camera with the arm check's arm 5.0 mm median, the arm check's camera with the nominal arm 4.9 mm. Anchoring W on the fixture tags (the tower pad is screwed to the plate, ±0.5 mm in the sim) instead of on the loose mat (±1.5 mm) brought the V1's median p95 from 7.1 to 6.5 mm.

**What the skip costs** (handheld lens, fixture anchor, nominal arm, no trim; a fingertip height corrected for the truth chain's missing `LIFT_M`): grasp p95 per kit median 6.5 / 7.1 mm (V1 / OMX), p90 10.3 / 10.5, worst 17.6 / 12.1 mm, against 1.8 / 1.5 mm; the fingertip from −14.9 / −16.4 mm to +7.5 / +4.3 mm of the intended height (the arm check: about ±4.4 mm). With the trim on the design envelope the worst too-low grasp would be −9.0 / −8.0 mm; that is ask-first and left out (N-S1). The guard, judged by `test_fixture_guard`'s harness at both residuals: HOME ↔ OBS uncalibrated 0.1 mm (V1, claw open, the column) / 29.5 mm (OMX) against 11.2 / 39.0 mm calibrated, never refused and independent of where near HOME the arm starts (±0.04 rad on joints 2–4); the V1's hover grid loses 7 hovers (r 0.11 m, the column side) reachable neither from HOME nor from OBS; the in-zone strict-vertical grid loses 7 of 411 (V1) and 1 of 453 (OMX) poses.

**The verification** (an independent Opus 5.5 verifier, before the merge): ship, four minor findings, three fixed before the tag — a skip went through while the panel's own way home ran (that program is started by the service itself and holds no start gate; now `_internal_running`), the robot accepted a skip over an arm check still in force (one rosbridge call would have thrown it away; now only after a refusal that asks for a new arm check, as the panel offers it), and after a refusal naming „Kamera von Hand vermessen" with a lens ready the page showed no such button. The fourth is documented: a skip holds the mat's print scale at 1.0 (2 % passes and doubles the grasp error; 3 % is refused). It also confirmed the mat check's split is identical (356 randomised inputs), that the record reproduces the skip-time camera (|G − I| ≤ 9e-11 after a JSON round trip, 80 kits), 16 of 17 server mutations caught (the survivor equivalent), and every number above.

**What shipped.** `autocal/camera_only.py` (`run`, `contract_baseline`), `mat_check.screen` split out of `run` unchanged (its 61 tests pass as they were) and `Measurement.fixture_xy_m` / `fixture_px`, the store's camera-only record, `read_baseline`, `baseline()`, `retire_arm_check` and `discard_camera_only`, the service's step `skip_arm_check` with its lens sources, the state key `skip`, the start gate's `[WARNUNG]`, the German sentences, the panel's `SkipArmCheckView` (the risks, „Ich habe die Risiken verstanden", the handheld step first), the kit guide's „Ohne Arm-Check fortfahren". Tests: `test_autocal_camera_only.py`, `test_autocal_skip.py`, the uncalibrated HOME ↔ OBS pin, the guard after a skip, the lockstep's sixth step and the skip warning, the panel and model tests.

### 2026-11-28, after 2.41.2: the executor's shutdown race is the stop, not a crash

**What happened.** Release 2.41.2's W4 `Smoke-test (opi)` failed in `record_fsm_smoke.py`'s `shutdown_sigint_after_two_episodes`: the child's `executor.spin()` raised `RCLError: failed to initialize wait set: the given context is not valid … wait.c:130` instead of returning, so after a correct finalize (2 episodes on disk, the marker gone, the resume fine) no result line was printed and the child exited 1. The SIGTERM twin passed; the server code was unchanged since 2.41.1, where the scenario passed.

**Why.** rclpy Jazzy's `Executor.spin()` checks `context.ok()`, then builds the next wait set with `_rclpy.WaitSet(..., context.handle)`. A shutdown in between makes that constructor raise `RCLError`, and `MultiThreadedExecutor._spin_once_impl` catches only `ExternalShutdownException` (raised when the shutdown lands during a wait). Once the context is down, every `SingleThreadedExecutor.spin_once` raises `RCLError` too. Reproduced deterministically with the real rclpy in the opi server image (`Context.ok` made to answer True once after `rclpy.shutdown()`): `spin()` raised exactly the CI's error, `spin_once` raised `RCLError: failed to create timer …`. The same race hit the node: `main()` ran its whole `finally` (the finalize first) and then died with exit code 1 and a traceback, the line the step-8 rig check reads; the sensor supervisor logged one spurious „sensor executor failure“; the studio camera's loop logged an error and retried every 0.1 s until it was stopped.

**The fix.** `physical_ai_server/ros_shutdown.py::ended_by_shutdown`: exactly `ExternalShutdownException` or rclpy's `RCLError`, and only while `context_ok()` answers False; anything else, and either type while the context is up, is still a failure. `main()`, `_sensor_loop`, `StudioCamera._spin_loop` and the smoke child use it; the smoke child records `spin_ended_by`. Tests: `test/test_ros_shutdown.py` (the rule, and the race reproduced in `main()` on stubs; the mutant without the handling fails 2), plus race rows in `test_sensor_executor.py` and `test_studio_camera.py`.

### 2026-11-28, release 2.41.2: the „Turm-Kamera" box refused a working camera

**What happened.** The first rig gate RG-1 attempt (an Innomaker U20CAM-1080P, the kit's camera, on a Windows PC running 2.41.1) ended at the setup's „Turm-Kamera (Turm-Kit)" box: „Diese Kamera liefert kein Bild mit 1920 × 1080 Bildpunkten. Die Turm-Kamera wurde nicht aktiviert." The camera does 1080p MJPEG at 30 fps. `camera_bridge.probe_scene_camera` gave that one sentence for every verifier fault and logged nothing else, so the cause was not recorded.

**What was wrong** (found by reading OpenCV 5.0.0's `modules/videoio/src/cap_msmf.cpp`, the GUI's `opencv-python` 5.0.0.93, and reproduced with simulated cameras; which of the two hit that camera is not measured):
- **The camera's start-up counted against the verifier's windows.** `CaptureVerifier.opened()` started both the 2 s silence (`SILENCE_S`) and the 3 s window (`VERIFY_WINDOW_S`) at the open, but Media Foundation starts the stream at the first `read()` (`grabFrame`'s first async `ReadSample`, which then waits up to 10 s), and V4L2 does the same. A camera whose every frame was a complete 1920 × 1080 JPEG was refused when its first frame took 2.0 s (`no_frames`), or 1.8 s at 15 fps in a dim room, or 1.0 s at 7.5 fps (`wrong_mode`). The Windows worker and the Pi node used the same rule, so such a camera would also have faulted on every retry, each retry starting it cold again.
- **MSMF may run 1080p in a format that is no JPEG.** `FormatStorage::findBestVideoFormat` ranks the camera's modes by size, then rate, NEVER by format, and a tie goes to the mode Windows lists first; `CAP_PROP_FOURCC` on MSMF selects an output conversion, not a camera format. With `CONVERT_RGB` 0, `retrieveVideoFrame` hands over the raw buffer as a 1 × N array whatever its format, so a camera Windows runs as YUY2 or NV12 at 1920 × 1080 @ 30 delivered buffers the verifier refused, and the „decoded fallback" the design relied on could never happen on MSMF.

**The fix.**
- `scene_split.CaptureVerifier` (both twins): the first frame may take `FIRST_FRAME_WAIT_S` (10 s, OpenCV's own MSMF grab timeout) after the open; the 3 s window and the 2 s silence count from the first frame. New read-only fields `opened_at`, `first_frame_at` and `passed` describe the open. Nothing else changes: the frame check, the decoded rate rule, `bad_frames`, the back-off, the state message.
- `win_camera.open_scene_capture` reads the camera's format back after `CONVERT_RGB` 0 (on MSMF `CAP_PROP_FOURCC` is then the native subtype's FOURCC) and sets `CONVERT_RGB` back to 1 for anything but MJPG, an unreadable format included, so the backend decodes and the verifier's decoded path (`MIN_MODE_FPS` 10) judges the mode. It returns a `SceneCapture` carrying that `SceneMode`.
- The probe runs the split's self-test first, retries an open twice 1 s apart (the previews have just released the device), treats a raising read as a failed read, names the cause (`SCENE_PROBE_REFUSED_DE` now only for the wrong size; `…_NO_FRAMES_DE`, `…_BROKEN_DE`, `…_TOO_SLOW_DE`, `…_UNCOMPRESSED_DE` only for the camera's own raw formats, `…_SELFTEST_DE`, and `…_FAILED_DE` for a probe that raised) and writes one Protokoll line, „Turm-Kamera-Prüfung: Windows liefert MJPG 1920×1080 bei 30.0 Bilder/s, Direktdurchleitung aktiv; erstes Bild nach 2.5 s; 20 von 20 Bildern in Ordnung (30.0 Bilder/s).". The worker's streaming line names the negotiated format instead of a fixed „MJPG".

**Review.** One independent verifier re-derived every OpenCV claim from `cap_msmf.cpp` and the timing examples, ran the suites and mutation-checked the new tests (undoing the timing change fails 14 tests, removing the decoded fallback 4). Its three minor wording findings are fixed: the success line, the worker's wrong-mode sentence and the probe-crash sentence no longer say „MJPEG“, and „unkomprimiert“ is said only for YUY2/YUYV/UYVY. Its one open limit: a camera that sends one early frame and then pauses about 2.5 s still fails with `no_frames`; the Protokoll line would show it.

**Proof.** The simulated cameras of the investigation (a start-up of 2.0–9.5 s at 15–30 fps, raw YUY2/NV12 buffers) are tests now (`test_scene_capture_worker.py::TheProbeAllowsForTheCameraStartUp`, `test_scene_split.py`'s start-up rows, `test_scene_capture_owner_guard.py`'s read-back rows against a fake MSMF that reports FOURCCs as OpenCV does). The split's self-test and the bit-exact goldens also pass under `opencv-python` 5.0.0.93 (on macOS arm64, not the Windows wheel). Still open: the camera itself, RG-1 (`docs/KNOWN-ISSUES.md`).

**Release.** Shipped alone as 2.41.2 (the owner asked for the fix to reach the students); Phase 0 moves to 2.41.3 (`SPEC-DECISIONS.md` Q1-B).

### 2026-11-25, release 2.41.1: the arm check's stillness window could never close on a real clock

**What was wrong.** The arm check records a pose only once the arm has rested: its joints moved less than 0.002 rad over 0.3 s (`workflow/autocal/service.py::capture_tick`). The window held only the readings at most 0.3 s old and asked them to cover at least 0.3 s. `_capture_loop` does one tick's work and then sleeps 0.1 s, so on a real clock two readings are always a little more than 0.1 s apart and none is ever taken exactly 0.3 s ago: the window covered about 0.2 s and the arm was never at rest. Every real arm check of 2.41.0 would have ended `too_few_poses`, and no kit could have been calibrated. The tests did not see it because their fake clock stepped exactly 0.1 s, which puts a reading exactly on the window's edge.

**How it was found.** The efficiency review of 2.41.0 (2026-11-24): its calibration sub-agent ran the real service on a real clock (V1, OMX, V1 under load) and nothing came to rest; the reviewer and then the main session reproduced the rule on `time.monotonic` (40 ticks, longest window 0.22 s, never still).

**The fix.** `_rest_window`: the window is opened by the NEWEST reading taken at least 0.3 s before the tick, so it always covers at least 0.3 s whatever the spacing (a slow machine's ticks 0.7 s apart prove rest from the second reading); readings older than that one are dropped, which bounds what the run keeps. Two guards came with it: a tick whose joints cannot be read clears the window and the look streak (no window bridges a reading that was never taken), and the pose-1 check counts rest from 0.3 s before the tick that proved it, never from an older reading across a stalled thread's gap. With exact 0.1 s steps the window is the one it was, so every earlier test passes unchanged. 20 new tests in `test_autocal_service.py` fail on the old rule and pass on the new one: real-timing spacings (a microsecond, 0.3 ms, 30 ms over a period, and seeded jitter 0.1001–0.16 s) capturing all 20 poses and writing the arm check, slow ticks, the full-window length, a failed reading, a long gap, the bounded list, and `_capture_loop` itself on `time.monotonic`.

**The review of the fix** (one independent agent, 2026-11-25) confirmed the bug on the original code (CPython's `time.sleep` never returns early by the monotonic clock, so the old rule could be met only by a reading landing in a 2 ns slot; the production loop on a real clock captured 0 of 3 poses at Mac, Pi and Celeron look times, the fixed one at 0.84–1.65 s into the dwell), found the old and new rule identical on 20 000 exact-step ticks (verdicts, windows, `still_since` within 1.5e-11 s), killed every part of the fix by mutation, and found the real-clock tests stable under full load. Its one fix-worthy finding was made live by the fix: `get_latest_follower_joints` returns the last cached message with no freshness check, and the V1 driver publishes nothing while its reads fail, so a frozen stream would read as perfect rest; simulated after pose 2 it put `droop_env` at up to 0.70 rad, which after 14 captures still passes the solve and `guard_margin` and then makes the tower guard refuse every motion behind a misleading droop warning. The node's `get_joints` for the calibration service now answers None while `_follower_joints_stale()` (jog's and replay's 1 s rule): it only drops readings, so no guard verdict changes (one more test). The capture's remaining timing questions — the pose-1 check's deadline, slow PCs' settle budget, a one-tick servo hunt, the hello window, the WorkflowManager reader's missing staleness check — are in `docs/KNOWN-ISSUES.md` for RG-10.

### 2026-11-21, release 2.41.0: the scene-camera tower — one camera on a tower, an automatic calibration instead of the touch-off, a guard that keeps the arm off the tower

**Why.** Roboter Studio's old calibration needed a ChArUco board, an L-jig, 20 photos and a fingertip touch-off at every lesson, and the old scene camera stood where the arms' own motions could reach it. The owner decided (D2–D15, then D45–D90 over six spec revisions) on one Innomaker U20CAM-1080P-S1 on a printed tower behind the arm (placement B, lens at F(−0.100, 0.100, 0.575), D55), split after capture so recording sees exactly today's 640 × 480 picture while Roboter Studio gets the full 1080p frame (D4), a printed mat and a clip-on target that calibrate the camera and the arm by themselves (D8–D10), the legacy calibration removed (D15), a guard that refuses any Roboter-Studio motion coming too close to the tower (D6, D34, D65), and the V1's HOME moved to the OMX's shape so it no longer stands in the camera's view (D46, D49). The third of three stacked releases (D62): 2.39.0 fixed the camera bridge, 2.40.0 shipped the dataset stamp dormant; this one wakes it.

**What** (commits `3ea74b1f` … `9bd5641d` on `feat/scene-camera-tower-autocal-c`; the invariants are in `CLAUDE.md`):
- **The camera**: `scene_split.py`, a byte-identical twin in `gui/app/` and `docker/open_manipulator/` — the profile's one value table, the half-size-decode-and-crop derivation pinned by goldens and re-proven by a self-test, the capture verifier with the end-of-image check of D59 (`88fda8ca`); the ingest node's hello (id 255), studio (id 16) and state (id 17) and the 640 × 480 size check (`66387908`); the arm container STATES the profile on `/edubotics/scene_camera_profile` (`2ea2735f`, D63: silence is unknown, never `legacy`); the Windows capture worker, hello senders, the „Turm-Kamera (Turm-Kit)" box and its probe (`d554ab32`); the Pi's `scene_camera_node.py`, the entrypoint's scene slot, the maintenance route and the start pre-flight (`88e7d63c`); the server's own `StudioCamera` node and the stated profile as the recorder's provider, with isolation guards G1, G2, G9 (`f8229801`).
- **The contract and the guard**: `scene_fixture.py` (the spec's block byte for byte, D77's revision-4 constants), `fixture_guard.py` (the box rule in revision 5's runtime shape, D72), the generated `arm_cells.py`, the reserved tag ids 400–586 (`00febbed`); the kit's prints from the contract (`c7041699`); the wiring into every Roboter-Studio motion, the observation ladder, the joint-1 window on replays and `/edubotics/home_glide_state` (`0a934c45`); the V1 driver's refuse-only activation-glide check and `/edubotics/tower_state` (`e911c536`, D53).
- **The calibration**: the Kannala–Brandt lens with its valid field and the diagonal tag centre (`04a12b07`); the chains, tag matching, the LM solver, the mat check, the arm check with the tower pose, the store and the texts (`88f6ce63`, with D84's fixes `aba300aa`); the arm model `CalibratedIK` with the contract's fingertip and the fixture's table as the grasp height (`cc5bfd69`, D86's provisional OMX value); the service — mat check, the arm check as an internal program, the observation pose, the program-start gate (`a20977aa`); the raise-only arrival trim (`288c2043`); the handheld lens step (`4277005e`) and its fixes D89-1 / D89-2 (`6ccea746`); the legacy calibration removed (`321a1d8f`); the React calibration panel, the kit in the simulator and the twin, the Ziel-touch heights from the fixture (`ed048ed9`).
- **The V1**: HOME `(0, 0.64, 0.64, 0, 0)` (`3ea74b1f`); the live placement hint on the Startseite and in the home-glide prompt, and the Pi's pre-stop dialog (`7fca9dda`); the Windows GUI's pre-stop dialog (`9bd5641d`); CI runs the real-detector tests (`7ea67511`).

**Changed on purpose.** A teacher installs the kit after the robot updates (D64) and runs the arm check once; Roboter Studio on the real robot then checks the mat at every start and asks for nothing else. „Tisch vermessen" and „Genauigkeit prüfen" are gone, and so is a real-robot Roboter Studio on a rig without the kit (it answers „Roboter Studio am echten Roboter braucht die Turm-Kamera (Turm-Kit) …" and keeps the simulator). The printed zone leaves the corner next to the tower out; the OMX's joint 1 turns ±100° in Roboter Studio; motions toward the tower are refused in German; the V1 rests lying forward. Recording, datasets, training and inference see exactly today's 640 × 480 picture (D1); the one change outside Roboter Studio is 2.40.0's stamp, now written by a tower rig. MANAGED_KEYS grew to 10 (GUI) and 14 (Pi); the composes gained `EDUBOTICS_SCENE_CAMERA_PROFILE` and `EDUBOTICS_ARM_TRIM` and lost the ten legacy calibration keys. The four version sites read 2.41.0.

**What it rests on, and what the owner accepted.** Every accuracy and safety number is a simulation or CAD: the build machine never saw the real camera, tower, mat or arm (`docs/KNOWN-ISSUES.md`, „Release 2.41.0", carries the 30-odd rig gates). Revision 5 sized the guard's residual constants as the tail of a stated error model; the owner dropped that and kept revision 4's constants, the largest values of its simulated sample (D77, risk R32), and dropped the marker-label tolerance (D79, R33). The OMX fingertip offset ships as the mesh placeholder 0.0026 m (D86), and the grasp-accuracy rig gate runs after its measurement (D87). The V1's new HOME was built without the bench test of its holding load (D49 (4)). Model quality with the tower viewpoint is unproven until the A/B study after the release (D59).

**Measured here** (process time, the build's own runs): the guard's CI budget p99 ≤ 50 ms per leg holds over 800 legs (`test_tower_guard.py::test_runtime_budget_here`, in a fresh child interpreter on one BLAS thread: run alone in the parent process, OpenBLAS's worker threads counted into the process time and failed it); a 120 s replay is judged in 0.13–0.49 s median, 0.89 s worst (WP-12); the V1 driver refuses 605 of 807 modelled limp starts, every one fallen back, and none of the 93 placed ones (smallest margin 30.1 mm); the arm model reaches 500 seeded zone targets per arm within 38.6 / 50.0 µm after refinement (WP-11); the capture's centre-stillness rule lets the arm check capture 400 of 400 simulated poses at full detector noise where the per-corner rule captured 244 (D89-2); the V1 driver's tower-state thread judged the glide 36 times in 20 s of simulated program motion (one judgement 32–33 ms median, 140–143 ms max over 200 of the fixture's limp starts) and once after X-C2, and a pure-Python 20 ms stand-in loop beside it went from a lateness p99 of 14.0–14.5 ms to 9.7–9.8 ms (9.5–9.9 ms with no thread).

**The CI budget, 2026-11-23 (D98).** On GitHub's runner the test measured the V1's legs at p99 48.9–52.4 ms run alone (61.5 ms and more under the parallel run), about 4 × the build machine's 12–13 ms, with the guard unchanged since 9855bacf; it had passed once (f404e918). The owner raised the CI bound from 50 to 75 ms. The Pi's bound (RG-GT, p99 ≤ 150 ms) and every verdict are unchanged.

**Fences.** `test/test_scene_fixture.py` (the block's sha256), `test/test_tower_guard.py` and `test/test_fixture_guard.py` (the rule, its proofs, the budget, the wiring), `tests/test_feetech_tower_check.py` and `tests/test_tower_state_topic.py` (WP-T1), `tests/test_scene_split.py` and `tests/test_scene_split_twin_lockstep.py`, `tests/test_scene_profile_value_table.py`, `test/test_studio_camera*.py`, `test/test_scene_isolation_guards.py`, the `test_autocal_*.py` family and `test_autocal_montecarlo.py`, `test/test_arm_model*.py`, `test/test_arrival_trim.py`, `test/test_observation_route_ladder.py`, `test/test_home_glide_state.py`, `test/test_legacy_calibration_is_gone.py`, `tests/test_calibration_state_lockstep.py`, `tests/test_gui_tower_stop.py`, and on the page `calibration/__tests__/`, `fixture/__tests__/`, `TowerHint.test.jsx`, `ActivationCard.towerHint.test.jsx`, `HomeGlidePrompt.towerHint.test.jsx`.

**Order with the LeRobot 0.6.1 port** (D62): that port ships after this release and rebases onto it (S9's checklist; the D14 → D58 → codec check → D4 order of 2.40.0's entry stands).

**Verification fixes.** The verification run closed, after the documentation commit: the driver's „oder aufrichten" (X-D88), the motion's own copy of the polyline judge (X-WP12-1: `motion._polyline_verdict` calls `TowerGuard.judge_polyline`), a handheld lens used only under its `camera_profile_id`, the runtime gate on one BLAS thread, the old calibration steps in the camera sentences (X-WP16-1) and the stale comments (X-STALE); the start gate refuses a real program on a `legacy` rig (X-LEGACYGATE); the driver's tower-state thread no longer judges the glide while a trajectory executes (X-C2); closing the Windows GUI and „Arme scannen" ask the same limp-fall question as „Stoppen" (X-C4); the Pi's stop dialog follows the running tier's profile (X-C5); and a step-gate test no longer fails under a loaded parallel run (it waited a fixed 50 ms). After it, the Windows check's worker reads a stack probe or a read that raises as `unknown` and always reaches its decision (such a failure had left the close button, „Arme scannen" and „Stoppen" ignored for the rest of the session; X-GUICHECK), and a 2 Hz re-send of an unchanged tower verdict sets no state (it re-rendered the Startseite card, the Pi's System tab and every home-glide caller twice a second; S-1). On 2026-11-23 a target-clearance check on the tower v3 meshes and the target print STLs found that the arm check could start anywhere, while the tower guard models the arm only: from the observation pose its first leg drove the clipped target through the tower column (X-TARGETSTART). The arm check now starts only at HOME (every arm joint within 0.10 rad, unreadable joints refused), the calibration panel offers „Arm in die Grundstellung fahren“ (step `home`, refused while a target tag is seen) and the teacher guide clips the target on only there; `test_arm_check_target_fence.py` holds the contract's plate box ≥ 30 mm from the tower boxes and the mat on the route from HOME (minima 68.6 / 60.9 mm, as on the meshes) and from every corner of the start box, and fails from the observation pose.

**Still open.** Every rig gate (RG-DRV, the driver's loops on the Pi, and RG-STOP's close and scan paths among them), the fingertip measurement and the A/B study, and the accepted residuals, all in `docs/KNOWN-ISSUES.md`, „Release 2.41.0".

### 2026-11-19, release 2.40.0: a dataset names its scene camera (D58), shipped dormant

**Why.** The scene-camera work planned next moves the scene camera to another place, so the same table is filmed from a second viewpoint. LeRobot's own resume check compares fps, features and robot type, not the view: a dataset continued across the change would hold episodes of both views, Daten could merge two such datasets, and a model trained on one view could drive a robot that films the other. The owner decided (D58) to stamp new datasets with the scene camera's profile, refuse a resume across profiles, add an eighth merge check and warn in Cloud-Inferenz — an explicit, narrow exception to the rule that the camera work changes nothing outside Roboter Studio — and (D61, D62) to ship that protection as a release of its own BEFORE any robot can record the second view, so that every robot already refuses to mix when the first stamped dataset exists. In this release every rig is `legacy`, so nothing a rig sees changes.

**What** (`6a5bb7ce`, `fb3b077f`; the invariants are in `CLAUDE.md`):
- **The robot.** `physical_ai_server/scene_provenance.py` (new, stdlib only) holds the stamp `meta/edubotics_scene_camera.json` (no file = `legacy`), its confined, bounded reader `dataset_profile`, the order-keeping writer `write_stamp` whose temporary file sits in the dataset root, never under `meta/`, the rule `resume_refused` (two known, different profiles only) and `LEGACY_PROVIDER`. A file and not an `info.json` key, because LeRobot ≥ 0.6 drops unknown `info.json` keys at its next write. `init_robot_control_parameters_from_user_task` injects `LEGACY_PROVIDER` into every DataManager, with or without Daten. `DataManager.check_lerobot_dataset` refuses a resume across profiles after D14's `_check_dataset_exists` and before LeRobot opens anything (then D4), and a session whose profile is `tower_v1` stamps the dataset it creates before its sync record; a failed stamp write ends the Start (`SCENE_STAMP_FAILED_DE`) and the next Start re-creates the empty folder through the incomplete-copy path, which is unchanged.
- **Daten.** `MERGE_CHECKS` gains `scene_camera` as its eighth, last id in `v3_surgery.py`, `daten/contract.py` and `datenContract.js`; `check_compatible` judges it only with two or more sources; `data_editor_v3._build` copies one source's stamp bytes verbatim and several sources' common stamp; every library entry names its `scene_camera_profile`, and the merge panel shows the row only when it fails or a stamped dataset is picked, so a `legacy` rig's panel keeps the rows it showed before. `test_daten_library.py`'s pinned entry key set gained the field.
- **Cloud-Inferenz.** `POST /inference/sessions` answers one additive key, `scene_camera_profile`, read anonymously from the training dataset's stamp at its pinned revision, best effort and at most `SCENE_LOOKUP_WAIT_S` (2.0 s) after the GPU start; the page reads the robot's statement on `/edubotics/scene_camera_profile` (silence is unknown) and warns above Start only when both are known and differ. Nothing publishes that topic in this release.

**Changed on purpose.** Nothing a student or teacher sees: a `legacy` session writes no stamp, so its dataset holds exactly the files it held before (`tests/test_data_manager_scene_provenance.py::TheCreateRule::test_a_legacy_or_unknown_session_creates_todays_files`), a stampless dataset reads `legacy` and is resumed and merged as before, and the page never warns. The cloud API's reserve answer gains its one key at the merge (W2; `docs/deploy/MERGE-CHECKLIST.md`), which every older page ignores. The four version sites read 2.40.0.

**Fences.** `physical_ai_server/test/test_scene_provenance.py` (reader, writer, rule, copies); `robotis_ai_setup/tests/test_data_manager_scene_provenance.py` (the resume and create rules and the node's injection without Daten, run without LeRobot and ROS so CI's python-tests job runs them; a refusal counts zero calls of `LeRobotDatasetWrapper.__init__`, `LeRobotDatasetWrapper.resume`, `LeRobotDataset.resume` and `LeRobotDatasetMetadata.__init__`, since LeRobot 0.6.1's `resume` runs no `__init__`); `robotis_ai_setup/tests/test_scene_provenance_daten.py` (the copies through `_build`, the contract in three places, the German sentences by the lint's rules); `cloud_training_api/app/tests/test_inference_scene_profile.py` (the anonymous read, the cache, the 2 s wait, every exit retrieving the lookup); `robotis_ai_setup/tests/test_scene_provenance_lockstep.py` (the API's and the page's names equal to the robot's, and the same verdict on every stamp body; the verification of collection A found the robot's `profile_id` check, `re.match` with `$`, letting a trailing newline through, so `write_stamp` itself could have written a stamp the API reads as `null` once a tower provider passes a profile id; it is `fullmatch` now, like the API's, and the lockstep allows no divergence); `model.test.js`, `useSceneCameraProfile.test.js`, `controller.test.js`, `CloudInferenceView.test.jsx`. `.github/scripts/daten_smoke.py` needs no change: two stampless sources pass the eighth check, and a test repeats its `stats` predicate on that shape.

**Order with the LeRobot 0.6.1 port** (D62): that port ships after the tower release and rebases onto it; its codec-family resume refusal composes AFTER this one and before D4 (D14 → D58 → the codec check → D4), and its rebase re-points the "nothing opened" fence as above.

**Still open.** Rig gate RG-B1 (`docs/KNOWN-ISSUES.md`, „Release 2.40.0").

### 2026-11-19, release 2.39.0: four camera-bridge fixes (the first-frame spin, the unknown-id flood, the 16:9 squeeze, the stop that never joined)

**Why.** The review of the scene-camera tower plan found four defects in the Windows camera path that are older than that plan. The owner decided to fix each one after a test that fails on the old code, and to ship the four as a release of their own, the first of three planned ones (these fixes, then the dataset's scene-camera stamp, then the tower).

**What** (`c5269a11`). Each "before" was measured with the new tests on the base `48b0c08c`, CPython 3.12.13 on a macOS host:
- **The first-frame spin.** `camera_bridge.py::_SenderWorker.run` started `last_seq` at −1 against the capture worker's `_latest_seq` of 0, so `wait_new` returned at once on every call until a frame existed: 1 621 849 calls in 0.3 s on a camera that never delivers; a separate probe of the same sender measured 1.02 s of CPU per second of wall time, a whole core (0.00 s after the fix). It now starts at the sequence `_CaptureWorker.latest()` reports and blocks (the test allows at most 10 calls in 0.3 s).
- **The unknown-id flood.** `camera_ingest_node.py::_publish` logged a warning for every frame of a camera id with no publisher (100 frames of id 9: 100 warnings). It now warns on the first frame and then at most once per `_UNKNOWN_CAM_WARN_INTERVAL_S` (10 s) per id, with the number dropped since; ids 0, 1 and 2 publish as before.
- **The 16:9 squeeze.** `_CaptureWorker.run` resized a frame of any other size straight to 640×480: a circle in a 1280×720 frame came out 300×400 px, in a 960×960 frame 400×300 px. It now centre-crops to the target's aspect first, so a 16:9 camera loses an eighth of its width on each side; 640×480 and 1280×960 frames send byte-identical JPEGs.
- **The stop that never joined.** `_CaptureWorker`, `_SenderWorker` and `_ExternalSenderWorker` kept their stop event in `self._stop`, which shadows `threading.Thread._stop`, a method `join()` calls: `CameraBridge.stop()` raised `TypeError: 'Event' object is not callable` at its first join, `gui_app.py::_stop_camera_bridge` swallowed it, no thread was joined and `timeEndPeriod(1)` never ran. Measured on 3.12.13; CPython 3.13 has no `Thread._stop` and joins fine; 3.11, which the GUI bundles, was not measured here. The attribute is `_halt` in the three classes and the `_ConnectMixin` the senders share.

**Changed on purpose.** A non-4:3 camera's recorded picture changes (a wider camera's sides, a taller one's top and bottom are cut instead of the whole frame being squeezed), so a dataset continued across the update mixes two views and nothing refuses the resume (`docs/KNOWN-ISSUES.md`, „Release 2.39.0"). The setup window's preview shows the same centre field (since fix round 1, below). The four version sites read 2.39.0.

**Fences.** `tests/test_camera_bridge_d21.py` (the spin, the squeeze and the stop; an OpenCV stand-in where no pixel is looked at) and `tests/test_camera_ingest_d21.py` (the flood; `tests/ros_stubs.py` loads the node without ROS); two existing assertions read `_halt` (`test_camera_bridge.py`, `test_phone_camera.py`). Rig gate RG-A1 is open (`docs/KNOWN-ISSUES.md`).

**Verification fix round 1.** The crop of a 1-pixel-wide frame rounded down to 0 rows, and `cv2.resize` raised on the empty slice inside `_CaptureWorker.run`, ending the capture thread without a German error (the squeeze before had stored such a frame); the crop now keeps at least one row or column (`test_camera_bridge_d21.py::test_a_one_pixel_wide_frame_is_still_stored`; every other size measured sends the same bytes as before the round). The release notes and `docs/KNOWN-ISSUES.md` had named only wide cameras as affected; a camera taller than 4:3 (CIF's 352×288, 5:4, square) is re-framed too and is now named. With it, by owner decision D82: the setup window's camera preview showed a non-4:3 camera's whole frame while the recording got its centre 4:3, so a student aimed a 16:9 camera at a picture an eighth wider on each side than the dataset's. `gui_app.py::_frame_to_photo_data` now crops through `camera_bridge.py::crop_to_target_aspect` before its display downscale, the crop arithmetic moved out of `_CaptureWorker.run` unchanged (21 frame sizes, 4:3, wider, taller and 1 pixel wide or high, store identical frames before and after the move), and a 4:3 frame's preview bytes are unchanged (`tests/test_gui_preview_crop.py`). `win_camera.open_capture`'s comment no longer calls the normalisation „a cheap resize".

### 2026-11-16, migration 060: the query statistics are closed (SA-22)

**Why.** 057 revoked SELECT on `extensions.pg_stat_statements(_info)` from `anon` and `authenticated` directly and accepted the read that remained through PUBLIC, believing that grant was `supabase_admin`'s and so out of the migrating role's reach. Measured on the hosted project on 2026-11-16: both views and the three `pg_stat_statements*` functions are owned by `postgres` (not a superuser there), and the PUBLIC grants were made by `postgres` itself (`=r/postgres` on the views, `=X/postgres` on the reader functions). Both request roles could therefore read every role's call counts and timings and the text of every statement run as their own role, i.e. every student's PostgREST and Realtime queries. No shipped path reached it (PostgREST serves `public` and `graphql_public` only), so it was defence in depth, but the owner asked for it closed.

**What.** 060 revokes SELECT on both views and EXECUTE on every `extensions.pg_stat_statements*` function from PUBLIC, `anon` and `authenticated` (calling `pg_stat_statements(true)` directly read the same data), and grants the two views and the two reader functions to `pg_read_all_stats`: Supabase's monitoring roles (`supabase_read_only_user`, `supabase_etl_admin`, `postgres` through `pg_monitor`) read them through PUBLIC until now and keep doing so; `dashboard_user` keeps its own grants and nobody new may reset the statistics. Its self-check aborts where the migrating role can act for the owner and only warns where it cannot. `ci.yml::migrations-replay` now fails on any request-role read of them, through any grant (`supabase_request_role_check.py`, `query_stats`), and the replay stub's comment says where the grant really comes from. Not covered by any CI: a Supabase upgrade of the extension, or a disable/enable in the dashboard, re-runs its script and grants PUBLIC again; the hand-run assertion file is read-only and may be run against the linked project to check (`docs/KNOWN-ISSUES.md`).

### 2026-11-15, after 2.38.0: the review's small findings (passwords, deadline, limits, rollbacks)

The independent review of 2.38.0 measured four defects that each reach a user or production quietly; all four are fixed in one PR.

- **Passwords of 73–128 bytes.** The rule said at most 128 characters, but Supabase Auth stores a bcrypt hash, which takes at most 72 bytes: against GoTrue v2.188.1 a 72-byte password was created (200) and a 73-byte one made GoTrue panic („bcrypt: password length exceeds 72 bytes") and the route answer its generic 500. 37 umlauts (74 bytes) were enough. The rule is now at most 72 UTF-8 bytes in all three places (`services/passwords.py::MAX_BYTES`, `utils/passwordRules.js::PASSWORD_MAX_BYTES`, `scripts/bootstrap_admin.py::PASSWORD_MAX_BYTES`), the sentence says that umlauts and other special characters count more than once, a string UTF-8 cannot encode is a German 400, and the three forms' `maxLength` is the same constant (`test_password_rule_lockstep.py` now requires that too: the renamed export had left it undefined, i.e. no cap, without any error).
- **The deletion deadline.** `due_by` added one month in UTC, while the pages show the date in Germany: a request at 01:30 on 31 March (still 30 March in UTC) showed 01.05 instead of the legal 30.04. It is now the END of the same German calendar date one month later (Regulation 1182/71 Art. 3(2)(c), clamped to the month's end), with that day's offset; the API image ships the time-zone data.
- **Three limits per school.** `/datasets` (20/min), `/me/tutorial-progress` (30/min) and `/me/export` (3/h) were counted per address, which since #55 is the school's NAT: a class uploading or stepping through a Lernpfad together shared one bucket. They are per user now (`_PER_USER_RATE_LIMIT_PREFIXES`; `edge_cases.py` proves two classmates behind one address get two buckets).
- **A release could roll production back.** W2 and W3 run one concurrency lane per ref, so a tagged release's deploy that waited for its approval while a later merge went live would deploy the older tag commit over it, and its health gate (its own commit) would pass. Their deploy jobs now check out the whole commit graph and run `.github/scripts/refuse_rollback.sh` after the approval and before `railway up`: a commit that does not contain production's (`/health` `commit`, `/version.json` `buildId`) is refused, unreadable production state is not judged, and a deliberate rollback is a hand dispatch with `allow_rollback=true` (`tests/test_refuse_rollback.py`, a real git history; run once against the live endpoints: forward allowed, v2.37.0 refused). Consequence: a merge to main while a release waits for W2's approval now fails that release loudly instead of rolling back silently.

Also corrected: `CLAUDE.md` said `release.yml` cancels on a newer tag (its group is keyed by the tag, so it cannot) and that 057 revokes `pg_stat_statements` (only directly: Supabase's PUBLIC grant keeps it readable); the launch to-do records the 2.38.0 release. The deploy-gate test's gaps (VD-03 and five more edits found by mutation) went to the E6 work, which rewrites that test.

### 2026-11-15, after 2.38.0: the node exits cleanly on an environment stop; R0-4 no longer flakes

**The node.** A review of the release booted the shipped 2.38.0 server images (opi native, amd64 emulated) under s6 with the `.s6-keep` entry and stopped them as compose does. The step-8 signal path held (SIGINT reached every launch child, `main()`'s `finally` ran through the recording finalize and the HF worker cleanup, the stop took 3.6–4.0 s), but the node's last line, `rclpy.shutdown()`, raised `RCLError: rcl_shutdown already called on the given context`: rclpy's own signal handler shuts the context down before `spin()` returns. Every orderly stop therefore ended with a traceback and the launch's `[ERROR] … process has died … exit code 1`, harmless to the data (the finalize runs first) but exactly the line the step-8 rig check reads. The CI smoke never saw it because its child ends with `rclpy.try_shutdown()`. The node now ends with `rclpy.try_shutdown()` too (A/B in the opi image: „process has finished cleanly"); `test_recording_shutdown.py` requires it as the finally's last call, and `test_recording_stop_budget.py::TheSmokeScenarioMirrorsTheNode` requires the smoke child and the node to shut the context down alike. Not changed: the sensor supervisor may log one `sensor executor failure 1: RCLError('failed to initialize wait set …')` when the context goes down mid-`spin_once` (its loop then ends on `rclpy.ok()`, so it never reaches the `os._exit`).

**R0-4.** `WorkshopPage.studioMode.test.jsx` „R0-4: a play button that enters the simulator for the student is announced too" failed once on PR #53's CI. Its `dispatchAction` runs outside `act()`, so `findByTestId('sim-stage')` can resolve before the passive effect that toasts; reproduced 1 in 30 runs with ten in parallel. It now waits for the toast (`waitFor`): 0 in 60 under the same load. Every other `dispatchAction` in the suite is already inside `act()` or followed by `waitFor`.

### 2026-11-15, launch item E6: W6 is started by hand, out of the tag's chain

**Why.** A review before going private found the last automatic path to the fleet: on a private repository under GitHub Free, Pro or Team an environment has no required reviewers, so `release.yml`'s W6 (`publish-gui-version`) would run on every tag without a stop and set `GUI_VERSION` on Railway; every Windows PC and Orange Pi installs that release on its next update check, and nothing moves them back (they only ever move to a NEWER version). The 2.38.0 release still relied on the approval stop the public repository offers („hold W6 until the tag's `.exe` and Pi tarball ran on real hardware"). Owner decision 2026-11-15: W6 by hand, before the repository goes private.

**What.** W6 moved out of `release.yml` into `.github/workflows/publish-gui-version.yml`, `workflow_dispatch` only (input `version`, and two optional inputs for the SHA-256 of the files the owner tested), one job under `environment: production`. `release.yml` ends in a `next-step` job that changes nothing and writes into the run summary that the release is uploaded and not advertised. Before it changes anything W6 checks: it runs from `main`; the channel `${{ vars.RELEASES_REPO || github.repository }}` is public and holds the published release `v<version>` with both assets fully uploaded; both download anonymously from the URLs `/version` will hand out; each download's SHA-256 equals the digest GitHub recorded at upload (the release asset `digest` field, `sha256:…`; measured on v2.38.0 in `edubotics-releases`: both equal the hashes the old W6 advertised) and, when given, the tested hash; the tarball's `pi_agent/VERSION` and pinned `IMAGE_TAG` equal the version. A failed check ends the run before the Railway CLI is installed. Then the unchanged `-opi` anonymous-pull gate (it withholds only `PI_AGENT_SHA256`), the pinned Railway CLI, and the five variables in the old order (`GUI_RELEASE_REPO`, `GUI_DOWNLOAD_URL`, `GUI_INSTALLER_SHA256`, `PI_AGENT_SHA256` with `--skip-deploys`, `GUI_VERSION` last), followed by the `/version` wait, which now also compares `download_url` and `installer_sha256`. The Railway step advertises the channel value the check step resolved (one source), and re-validates every value's shape before its first call.

**Changed on purpose.** The old W6 advertised the `.exe` with an empty hash when its download failed, and ignored a failed Pi tarball (an ordering-only `needs`). The manual W6 refuses both: the owner tests both files before starting it, so a release without one of them is not ready. Started with the previous version it is also the rollback of an advertisement (`DEPLOY.md` „A bad release after W6").

**Fences.** `tests/test_deploy_approval_gate.py`: the six gated jobs now name `publish-gui-version.yml`; `W6IsManual` holds its trigger to `workflow_dispatch`, every check before the CLI install, the five sets in order with only `GUI_VERSION` redeploying, and no other workflow setting those variables or starting W6 (with negative controls). New `tests/test_publish_gui_version.py` executes the four step scripts under bash with a stand-in `curl` (API, downloads, `/version`, registries) and `railway`: 15 refusals that leave no outputs and no Railway call, the tested-hash and leading-v cases, the `-opi` gate's four verdicts, the exact `railway` argument list, and the verify step's field checks; nine hand mutations of the workflow (no digest compare, no tarball version check, a token on the download, `GUI_VERSION` with `--skip-deploys`, …) each turned a test red. `test_ci_supply_chain_pins.py`, `test_publish_lists_lockstep.py` and the cloud API's `test_version.py` read the new file. zizmor 1.25.2: no findings, the same 8 ignored / 64 suppressed as `main`; actionlint (with shellcheck) clean.

**The approval-gate test, hardened (the review of 2026-11-15; VD-03 closed).** A mutation run on a copy of the workflows had found edits that left `test_deploy_approval_gate.py` green: an `if:` on W1's `validate` job (skips apply-production through `needs`), `continue-on-error: true` on apply-production (a failed migration reads as success and W2 deploys), a checkout of another ref inside it, `cancel-in-progress: true` on W1, and `&& needs.version-preflight.outputs.version == ''` in the `supabase` job's `if:` (the evaluator read the unknown name as null, and `null == ''` holds); VD-03's four were still open too. The evaluator now parses to a tree and evaluates lazily (GitHub's short-circuit, the status functions), and an unknown name is an error: every scenario states each input explicitly (`inputs_context`: null for an input the arrival does not carry). `ProductionJobsCannotBeSkippedSilently` simulates the job graph of W1, `release.yml`, W2, W3 and W6 for each way a production run arrives (implicit `success()`, a skipped or failed need skips a job) and fails on a production job or step that would be skipped, a production job or `release.yml` deploy call that runs after a job it needs failed, `continue-on-error` in a production job, its upstream or the refuse job, a checkout `ref:`/`repository:` or a tree-changing git command in a production job (`git fetch` and `git merge-base` stay allowed, for the rollback guard on `fix/review-findings-2-38`, whose W2/W3 pass these rules), and `cancel-in-progress: true` on a production workflow (`release.yml`'s newer-tag-wins rule exempt, recorded as a residual). Twenty mutations are its negative controls, each checked to fail for its intended reason (two first failed for an incidental one and were fixed: a malformed mutation and `release_call_problems` evaluating `always()` without a job status). The negative controls of VC-07 also run with an explicit `target: production` in the call, which now passes (VD-03's last point), and the callee-default control judges a call with its `with:` block removed, so a release.yml that names `target: production` does not trip it (found by the review session's run against such a copy: the control had read the shipped call).

**Cost.** Merging redeploys the cloud API once (W2's path filter sees `test_version.py` and two comment edits); its code is unchanged. Unproven until the next release: a real dispatch against the real channel and Railway.

### 2026-11-11, E1: the cloud API and EduBotics.exe install only hash-locked Python dependencies

**Why.** The security review of 2026-10-25 (P0-9) left one part open: the cloud API's `requirements.txt` was pinned `==` (except `modal>=1.6,<2`) but installed without hashes, every transitive package floated, and the installer build ran an unpinned `pip install --upgrade pip` and then `pip install -r requirements.txt` with only PyInstaller pinned. A compromised index or a re-uploaded file would have reached the production API and the `.exe` every school PC runs elevated, unnoticed.

**What.** `.github/scripts/python_locks.sh write` runs `uv pip compile --generate-hashes` (uv 0.11.32, itself installed from a hash lock) once per target: the API (Python 3.12, manylinux x86-64; 69 packages), the GUI (`requirements.txt` + the new `requirements-build.txt` with PyInstaller 6.22.3 and its hooks 2026.9, Python 3.11, Windows x86-64; 16 packages, exactly what built v2.37.0 in release run 41416948649), the GUI's build backend (`wheel==0.45.1`) and uv. Every install is `pip install --require-hashes --only-binary :all: -r <lock>`: the API Dockerfile, W2's import probe, W5 and the new `ci.yml::python-locks`, which compiles every lock again into a copy and diffs it (uv keeps the versions an existing output pins, so the check reproduces a lock byte for byte until its input moves). `tests/test_python_hash_locks.py` holds the shape; `PyInstallerPin` now reads `requirements-build.txt`.

**The one package without a wheel.** pywebview needs `proxy_tools` 0.1.0, published only as an sdist. pip's build isolation would fetch setuptools and wheel unchecked, so W5 builds it with `--no-binary proxy-tools --no-build-isolation` from the runner's setuptools 65.5.0 (bundled with Python 3.11, left out of the GUI lock: PyInstaller bundles from it, as for every earlier installer) and the hash-locked `wheel==0.45.1`, the last release whose own `bdist_wheel` setuptools below 70.1 needs, installed first.

**Proven, not assumed.** The API lock installs into a clean Python 3.12 with the hashes and imports `app.main`; the GUI lock's hashes match the Windows wheels; `proxy_tools` builds without isolation on Python 3.11 with setuptools 65.5.0; `python_locks.sh check` passes and fails on a drifted lock; seven mutations (a lock version, an unpinned entry, a Dockerfile without `--require-hashes`, the probe installing the `.txt`, a package beside the lock, a uv version, setuptools kept) each fail the tests. **Not proven:** the Windows build itself, until `release-installer.yml` runs by hand before the tag.

### 2026-11-11, merge day: #50 in production, 053–059 applied, and the client address on Railway

**What happened, in order.** #50 merged as `91a383ea`. W2 approved by the owner: `/health` named the merge commit with `schema_ok: true` on the 052 database, `/version` unchanged (legal links null), a forged bearer 401, `/docs` 404. W3 approved: `/version.json` names the merge commit, the CSP header is `Content-Security-Policy-Report-Only`. The admin enrolled TOTP right after W3 (one verified factor, created 19:43 UTC, verified 19:45; the database held none before) and used the dashboard (a 5-hour grant to a teacher at 19:45:24, ledger row 11). Before W1 the data 053 and 059 change (`public.jetsons`' one row, `inference_runs`, every `users.hf_username`) was copied read-only and every table fingerprinted (row count and md5 over the sorted `to_jsonb` text of its rows; `inference_runs` without `jetson_id`), once at 19:14 and again right before W1 because the grant had changed `credit_ledger` and `credit_accounts`. W1 by hand (run 67, 19:48–19:49 UTC) applied 053 … 059.

**Read back after W1.** All 22 remaining tables equal to the fingerprint; `public.jetsons` and `inference_runs.jetson_id` gone; `hf_reserved_namespaces` holds the organisation; no `users.hf_username` and no `datasets` namespace reserved (059 cleared nothing). The request roles: no table-level privilege, exactly the allowlist's 51 SELECT columns (compared name by name with `supabase/request_role_allowlist.json`), exactly its 9 EXECUTE grants, no storage policy, no public bucket; `rls_is_admin()` names `aal2`; `trg_users_require_provisioned` is DEFERRABLE INITIALLY DEFERRED. From outside with the publishable key: `users` (read and insert), `trainings`, `datasets` and `rls_is_admin` answer 42501, `jetsons` and `start_training_safe` 404, `/auth/v1/signup` `signup_disabled`, the `releases` bucket „Bucket not found", `extensions.pg_stat_statements` PGRST106 (the schema is not exposed; its read through PUBLIC, the extension's own grant, stays as documented). The security advisor: only the deliberate grants (four anon inference RPCs and `update_training_progress`, the three `rls_*` helpers) and the Pro-only leaked-password check; 054's two findings are gone. The robots' v2.37.0 SPA reads exactly what main's does (`useSupabaseTrainings`, `useGroupDatasets`, `useSupabaseWorkflows`, `useSupabaseTutorialProgress` unchanged since the tag), so the PCs keep working until the release. Correction: the Supabase CLI (2.122.0) prints none of the migrations' NOTICE/WARNING lines, so the checklist's „the W1 log names each self-check" was wrong (MERGE-CHECKLIST §4 step 1 now says what to read instead).

**The client address on Railway.** The check of `DEPLOY.md` §3c step 5 (35 requests to `GET /inference/usage`, 30 a minute per address without a token) gave no 429 from the owner's laptop, with a rotating forged `X-Forwarded-For` and again without one. From a cloud sandbox: 35 on ONE kept-alive connection → 30 × 401, then 429; 35 on separate connections (with no header, a rotating one, a fixed one) → never; `/health`'s `boot_completed_at` identical on 12 connections (one process, not replicas); the sandbox itself leaves through at least five addresses. Railway's forum explains the laptop's result: the edge overwrites `X-Forwarded-For` with `[client, edge server]`, the edge server differs per connection, and Railway documents `X-Real-IP` for the client. So the merged rule (the right-most entry, written for a proxy that appends to a client-written header) counted every per-address limit per edge server; the pre-merge code's left-most entry had been the client on Railway. Owner decision: fix after merge day. Fix: `CLIENT_IP_SOURCE` in `app/edge.py`, default `x-real-ip` with the right-most rule as its fallback, `forwarded-for` (the merged rule) and `forwarded-for-first` (the left-most) as switches, so a correction is a Railway variable; `edge_cases.py::ClientAddressSource` (10 cases; three of them fail with the `x-real-ip` branch disabled). It is proven by the owner's two curl runs on the deployed fix (`DEPLOY.md` §3c step 5), which passed on 2026-11-15 (#55 live as `06d90042`: a 429 across separate connections, and with forged, changing headers).

**The amd64 server image did not build.** `docker-publish` on `91a383ea` (run 141): the opi leg built, the amd64 leg failed at the thin Dockerfile's pip step with „Cannot uninstall cryptography 41.0.7, RECORD file not found. Hint: The package was installed by debian": the ROBOTIS amd64 base (Ubuntu 24.04) carries apt's `python3-cryptography`, and #50 added `cryptography==49.0.0` to that step; no pull request builds the images, so the verification rounds never ran it. Reproduced on this session's Ubuntu 24.04 Python 3.12 with apt's 41.0.7 (the same error), and the fix proven there in both situations: only apt's copy (49.0.0 goes to `/usr/local/lib/python3.12/dist-packages`, which `sys.path` searches first; an encryption round trip works; one metadata set) and a pip copy 44.0.0 already in `/usr/local` (a normal install replaces it; one metadata set); the system Python was restored afterwards. The step now installs `cffi>=2.0.0` with the rest and `cryptography` on its own, `--ignore-installed` only when the copy Python finds first has no `RECORD`, and asserts the metadata version too.

**A flaky React test.** #56's first CI run failed `react-tests` on `StudentProgramsDrawer.test.jsx`'s „switching file shows the other one" (#56 changes no React code): it clicked the second file before the lazy CodeMirror viewer showed the first, and the re-render took 1.1 s on the runner, beyond `findBy`'s 1 s default. The test now waits for the first file's text, then switches, each wait with 5 s; what it asserts is unchanged.

**Still open after merge day (owner).** The admin password of 12+ characters; `MERGE-CHECKLIST.md` §4 steps 2, 4, 5 and 7; telling the teachers about „Löschanfragen"; the CSP decision after a quiet week.

### 2026-11-11, the owner's pre-merge steps, an architect review of the plan, and the corrected dates

**Why.** Before the launch branch goes public with the pull request, the two holes it documents had to be closed in production first, and the whole plan (merge, release, private switch) was reviewed end to end by an independent architect pass (read-only, against the code, `origin/main` and the live facts).

**Closed in production by the owner, each read back.** Sign-up off (`/auth/v1/settings`: `disable_signup: true`); the public `releases` bucket and its policy „Service role upload to releases" deleted (an INSERT for every signed-in account, up to 300 MB a file, so with open sign-up anyone could host files under the project's address; only the owner's two files were in it); the early test account `teststudent@robotis-ai.test` and the test teacher `t.terst` deleted. Checked without a change: ES256 is the current signing key and HS256 only „previously used"; `postgres` reads `auth.users`; `/version`'s hashes equal GitHub's asset digests; Railway's `SUPABASE_URL` is the issuer the new API expects, `SUPABASE_JWT_SECRET` was never set (so the retired Jetson never received the legacy secret), `AUTH_VERIFY_MODE`, `TRUSTED_PROXY_HOPS` and `LEGAL_*` are unset; no Supabase GitHub integration; nothing but the `releases` bucket could stop 057's self-check. The owner created the `production` environment with a required reviewer. Owner decisions: auto-confirm and the password minimum stay as they are; no key is revoked anywhere (what works today keeps working: the cloud API runs on Railway's own `R2_*` and `MODAL_TOKEN_*`, the latter for Cloud-Inferenz).

**What the review changed in the plan.** A database backup before W1 (the rollbacks restore schema, not data); the merge's order set by the approvals (W2 → login smoke and the client-address check → W3 → TOTP enrolment → W1); TOTP switched on last; never revoke the legacy HS256 key (the legacy anon and service_role keys are signed with it); fielded Pis are unclaimed after the 2.38.0 update, so schools are told before the tag and W6 is held until a real PC and a real Pi ran the tag's files; a rollback for a bad release (reset the advertised version on Railway; clients only move forward); the private switch needs a budget for Actions and the runner and artifact limits checked; the stale „W1 fails since May" note in `PIPELINE.md` (W1 applied 052 on 2026-11-02). `docs/KNOWN-ISSUES.md`'s launch to-do and `docs/deploy/MERGE-CHECKLIST.md` carry the result.

**The dates.** The launch work was committed on 2026-11-09 and 2026-11-10 (git and a server clock agree), but earlier text dated it 2026-11-10 … 2026-11-15. `CLAUDE.md` and `docs/` now carry the commit dates (2026-11-09: going-private follow-up, Jetson, steps 2, 3, 4, 5, 8, 12; 2026-11-10: the audit, wave A, the audit fixes, rounds B–D); test data, plan file names and the audit's own date stayed. Code comments still carry the later dates; the finding IDs are the reliable reference. Migrations 055 … 059 keep their later timestamps; the next one must sort after them (`CLAUDE.md`, Migrations).

### 2026-11-10, verification round D: the replay bypass and the checklist's invited accounts

**Why.** An independent verification of `8e8a86bf` (round D: every suite, a private PostgreSQL 16, a real PostgREST 12.2.12, the real `nginx:1.27.5-alpine`, attack code against the node's own wiring) found ten of round C's eleven fixes holding, no P0 or P1, one P2 and six P3s. The owner chose to fix the P2 and the checklist wording and to record the rest (option 2), with no further verification round.

**VD-01 (P2), fixed.** VC-05's „no envelope opens twice" hashed the client point AS SENT. ECDH uses only the shared point's x-coordinate and neither the HKDF nor the AEAD binds the point, so the negated point `(x, p − y)` decrypts the same value: the verifier put a classmate's token back into the slot after their sign-out, through the node's own `/register_hf_user` path, with a byte-identical replay refused and the negated one accepted. `hf_token_crypto.py::RobotKey.decrypt` now digests the context, the x-coordinate (`point[1:33]`, the point is always the uncompressed 65 bytes `parse_wire` admits), the iv and the ciphertext. On P-256 (cofactor 1) only `±P` give one shared x, so the x-coordinate is the point's whole identity here. `test_hf_token_crypto.py::TestReplay::test_a_negated_client_point_is_the_same_value` (three contexts, both orders) failed 6 of 6 before and passes; the verifier's own probe and node-level attack now read „replayed" and the slot stays empty.

**VD-02 (P3), fixed.** `docs/deploy/MERGE-CHECKLIST.md` step 5 labelled an account the owner invited from the Supabase dashboard `SIGNED ITSELF UP` and called that proof: GoTrue logs the invitation as `user_invited` by the admin and the acceptance as `user_signedup` with the INVITEE as actor (`verify.go::signupVerify`). Both queries now check `user_invited` first (only an admin can invite) and list such an account as `INVITED from the dashboard` for review. Re-run on a fresh 052 replay with the fixer's and the verifier's seeds: with the audit log, the invited teacher reads „INVITED from the dashboard" and every self-made account (the admin, the teacher, five students) is still caught; without it, nothing changed; all three queries pass `BEGIN READ ONLY`.

**Recorded, not fixed (owner decision).** VD-03 (four workflow edits the approval-gate test would miss, none present today), VD-04 (two overclaims, now corrected in the docs: `release.yml`'s `skip_supabase` dispatch input skips W1 on purpose; an error-log line can contain `csp-report {` through a client-chosen Referer), VD-05 (a session holder can force a key rotation cheaply, with a false „neu gestartet" sentence), VD-06 (pre-existing: „Abmelden" still waits for a push already on the wire) and VD-07 (a browser on the Pi itself at `localhost` with a failed marker takes the loopback path). Each is in `docs/KNOWN-ISSUES.md` with its trigger.

### 2026-11-10, verification round C fixes

**Why.** An independent verification of `6549a44d` (round C: every suite, a private PostgreSQL 16, a real PostgREST 12.2.12, real nginx, a real Docker daemon) found every round-B fix doing what it said for the case it was written for, and two P2s and nine P3s around them:

- **VC-01 (P2).** VB-03 held only while the page knew it was on a Pi. `utils/piMode.js::fetchPiMarker` answers „not a Pi" on a network error or after 4 s and the page stayed so for its lifetime; a Pi page in that state still reached the Pi's rosbridge (the robot cookie of an earlier load) and pushed the token the Windows way: encrypted for the topic's key, which any session holder can forge, or in the clear after a forged keyless state.
- **VC-02 (P2).** `MERGE-CHECKLIST.md` step 1.5 trusted `public.users.created_by` (own-row writable until 055) and `role` (until 044), so the very accounts it hunted could hide.
- **VC-03.** `readAgentRobotKey` had no timeout and ran inside the token queue: an agent that never answered held the sign-out's clear for ever.
- **VC-04.** `pi_agent/robot_key.py::read_key` opened before it checked: a FIFO at the key path hung the request thread.
- **VC-05.** A captured `enc1:` value could be replayed to the node for its whole run (a classmate's token back after their sign-out).
- **VC-06.** The Cloud-Inferenz start carried its connect and edge tokens in the clear over rosbridge, VB-03's root cause.
- **VC-07.** The approval-gate test read only `release.yml`'s `uses:` line: a `with: target: branch` would have made every release skip its migrations.
- **VC-08.** The checklist told an API rollback to roll back all seven migrations; three suffice.
- **VC-09.** VB-06's docs said a refused CSP report request logs nothing; nginx still writes its error line.
- **VC-10.** A Pi whose state flips claimed↔unclaimed made a tab mint tickets in a tight loop.
- **VC-11.** DEPLOY §3b still said the merge deploys the database; a rollback with target `branch` rolled back production; the test's evaluator bound `!` too loosely; an English class name in a German agent line.

**What changed.**

- **The page decides „remote" from itself** (`utils/pageHost.js`, `utils/robotLocality.js`): a page whose own host is not exactly `localhost`, `127.0.0.1` or `[::1]` is remote whatever the marker said, since the Windows GUI opens exactly `http://localhost/` and the student nginx serves no other Host. A remote page encrypts only for the agent's key and never sends a plain token; an agent that never answered is `robot.agentUnreachable`. PiModeProvider applies the same rule, so the robot login, its hygiene and the sign-out's logout run on a Pi page whose marker failed; the marker now only adds Pi mode to a loopback page (a kiosk browser on the Pi). Pi-mode branches reviewed and left alone: `rsControlBase` (routing; the `:8769` bridge refuses a foreign Origin), `authGate`'s offline escape and the claim screen (the agent and nginx enforce the session), `PiUpdateGate`, `StartupGate`, `HealthCard`/`HeartbeatStatus`/`RecordPage` wording, `videoStreamBase`/`localRosbridgeUrl` (vestigial). All now follow the fail-closed provider anyway.
- **The token queue never holds a clear**: every agent read is bounded (`AGENT_KEY_TIMEOUT_MS`, an abort plus our own timer for a fetch that ignores it); a push prepares on its own queue and queues its call only when ready; a clear bumps an epoch, goes on the call queue at once and drops every push still preparing (`robot.superseded`), while a push already on the wire is still followed, never overtaken.
- **`read_key` never blocks**: `O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC`, a regular file only, a bounded read; tests for a FIFO (with and without a writer), a symlink to one, a directory, a device node, a 1 GB sparse file.
- **Every envelope opens once per key**: `RobotKey.decrypt` records the SHA-256 of the DECODED parts and refuses a repeat (`HF_TOKEN_ENC_REPLAYED_DE`); only canonical base64url is accepted, because Python's decoder ignores the unused low bits of a last character and a digest of the string would have called a re-encoded value new. A full record (`MAX_SEEN_WIRES`, 1024) refuses everything as `stale` and the node rotates the key (`_rotate_token_key_if_exhausted`: file, attribute, topic, one lock), so flooding never evicts a digest worth replaying. A replayed clear needs nothing: clearing is `''`, which any session holder may send.
- **The cloud session tokens ride the envelope** to a remote robot, the connect token under `CLOUD_SESSION_CONTEXT`, the edge token under `CLOUD_EDGE_CONTEXT`, for the agent-served key; the node opens them before its regexes (`_cloud_tokens_from_wire`, four German refusals), once each; an older robot refuses an envelope as `BAD_SESSION_DE`; the `.srv` is unchanged. `cloudTokenCrypto.test.js` / `test_cloud_token_crypto.py` hold the two sides equal byte for byte, the context strings included, and the `[CLOUD]` gate opens a cloud envelope.
- **W1 acts on production only**: apply-production and rollback demand `target == production`, and `refuse-unsupported-target` fails the run for any other target. The test proves the release's call applies to production for a tag and a dispatched release (five mutations and a changed callee default are caught) and evaluates `!` with GitHub's precedence.
- **The checklist's sign-up search** is two read-only queries on what an account can never write: Supabase Auth's audit log (GoTrue logs the admin API's create as `user_signedup` with the actor `service_role` and a `/signup` with the new user as the actor; read from `supabase/auth`'s `admin.go`, `signup.go` and `audit_log_entry.go`), the server's `@edubotics.local` login e-mail and the creator/classroom chain; every admin and teacher is listed by name. Proven on a 052 replay (stub + 000…052) with the verifier's evasions and the honest cases, with and without the audit log: with it all six self-made accounts (a plain sign-up, the self-stamped `created_by`, a self-made admin, a self-made teacher with a leaked admin id, a sign-up with an `@edubotics.local` address and a leaked teacher and classroom id, an auth account without a profile) are caught and no honest one is listed; without it five are listed (the self-made admin and teacher by name, for the owner to recognise), an operator-moved student shows as a hint, and the leaked-ids sign-up sits in its teacher's class list, which the checklist asks the teachers to review. The old query caught two of the six.
- **The API rollback** is 059 → 058 → 053. Checked against production's release `f964555e`: its SPA's one direct read is `trainings` `LIVE_COLUMNS` (identical to today's, all granted with `user_id`), its Realtime consumers are unchanged since, and on a replay with 059/058/053 rolled back and 055–057 applied every column they read stays readable; the old teacher web's `jetsons` channel (restored by the 053 rollback without request-role grants) only ever triggered an API refetch and has no writer left.
- **CSP docs**: a refused report request writes no access line, only nginx's error line naming `/csp-report` (never the body); the week's search is `csp-report {`. Kept rather than an `error_log /dev/null`, which would hide a broken sink.
- **The robot login pauses after an „unclaimed" hand-over** (`FLIP_PAUSE_MS` = 15 s, then one retry; a new token still exchanges at once): the verifier's flipping Pi now costs 2 mints in 5 s and 10 in 60 s (before: heap exhaustion under fake timers; 31 in 5 s against a rate-limiting cloud).
- **The flaky hello-deadline test** (`test_code_rpc.py`): on AF_UNIX, Linux turns a close with unread input into ECONNRESET at the peer (`unix_release_sock`); a drip byte landing between the server's last read timing out and its close made the correct close look like a reset. The test now takes both as the close, keeps the time bound and checks the server's end is gone.

**Residuals** (`docs/KNOWN-ISSUES.md`): an envelope the node never received can be delivered once until its next key; the bind-mounted key directory sits in the host's `/run` tmpfs (a size-limited mount would bound a root process in the container); without the audit log a sign-up with leaked teacher and classroom ids needs the teachers' class-list review; an older robot image refuses the cloud envelope until the robot images match the page.

### 2026-11-10 — verification round B fixes; database deploys by hand

**Why.** An independent verification of `83da9ee3` (round B: every suite, a real PostgreSQL 16, a real PostgREST 12.2.12, real nginx, a real Docker daemon) found the code mergeable but the merge itself not ready, plus one P2 and four P3s:

- **VB-02 (P1).** The SA-13 approval gate (`environment: production` with required reviewers) does not exist on a PRIVATE repository under GitHub Free, Pro or Team — GitHub's „Deployments and environments" documentation: required reviewers there are for public repositories only. On such a plan the environment approves nothing and a merge fired W1, W2 and W3 at once, in no order.
- **VB-01 (P1).** `MERGE-CHECKLIST.md` predated the audit fixes: it named neither 053, 057, 058 nor 059 (production is at 052, the merge brings 053 … 059) nor the owner steps they need, and its rollback advice („redeploy the previous API") takes the API down — the production API exits at start-up on a 053 database (measured: „Schema probe failed at startup — Cloud API exiting"), while the new API serves on a 052 database (measured: `schema_ok: true`, 12 routes 200). 058 makes the old API's account creation fail.
- **VB-03 (P2).** On a Pi any robot session could forge `/edubotics/hf_token_state` and advertise `/register_hf_user` over rosbridge (no capability restriction in the launch), and so read the next student's Hugging Face token — the „active LAN attacker" residual was in practice „any classmate".
- **VB-04 (P3).** After a factory reset and a re-claim a tab holding the Pi's old `pi_id` got its ticket refused twice and stopped trying.
- **VB-05 (P3).** The firewall's real-kernel test skipped on GitHub's unprivileged runner.
- **VB-06 (P3).** `/csp-report` logged an empty `csp-report` line for every refused request.
- **VB-08 (doc).** KNOWN-ISSUES said 057 had never met a real PostgREST.

**What changed.**

- **W1 never runs on a push (owner decision).** `supabase-migrate.yml` has no `push` trigger: the database changes only through a release tag (`release.yml` calls it) or the „Run workflow" button; the PR branch preview, `workflow_call` and `rollback_to` are unchanged, and `environment: production` stays (it binds on a public repository or with Enterprise). Inside a reusable workflow `github.event_name`/`github.ref` are the caller's, so apply-production accepts the event `push` only for a `refs/tags/v` ref. `test_deploy_approval_gate.py::MigrationsAreManual` evaluates both gated `if:`s with a small evaluator of GitHub's expression subset (loose `null == ''`, case-insensitive strings) for a push to main, a release tag, a dispatched release and the button, and fails on a regained push trigger; run on the OLD workflow it reads a push to main as an apply.
- **The merge checklist, rewritten for this merge.** Merge (W2 and W3 deploy) → the new API's `/health` (`commit`, `schema_ok`) → W1 by hand → the live checks, with every owner pre-step (the `releases` policy and bucket, sign-up off, a read-only query for self-registered accounts, `postgres` reading `auth.users` for 058 (VB-07a, query given), the update channel's pinned shape (VB-07b), ES256, TOTP, the password minimum, step 4's variables, the environment) and a rollback table, 059 → 053 newest first, the 053 rollback before ANY API rollback. DEPLOY.md §0, §1 (053, 055, 057–059) and §3c, PIPELINE.md, KNOWN-ISSUES and CLAUDE.md Rule §6 follow.
- **VB-03.** The node also writes its public key to `/run/edubotics-robot-key/hf_token_key.json` (atomic, 0644, before the first state publish, only where the directory exists); the opi compose and its twin bind-mount that host directory onto physical_ai_server; the agent creates it before every robot-tier `up` (the host's `/run` is a tmpfs, and the agent's repair rule only replaces files; were it missing, Docker's short syntax creates it root-owned, which the root agent reads too) and serves it on `GET /robot-key` behind the robot login, validated (regular file, no symlink, ≤ 4 KB, exact schema, `kid` = sha256 of the point). The Pi's page encrypts only for the agent's point and only while the topic names the same `kid`, re-reading both three times a second apart, then says so in German. rosbridge's capability globs were read in the current `ros2` branch: `topics_pub_glob` exists apart from `topics_glob`, but `services_glob` gates calling AND advertising a service alike, and the shipped image's version was not read — a follow-up with rig gate RB-1, not shipped.
- **VB-04.** `piAuth.js::exchange` and `claimPi` re-read `/auth/state` once after the second `ticket_rejected` and mint once more for a changed id (five vitest cases, red before the fix).
- **VB-05.** `ci.yml::python-tests` runs `test_pi_firewall_netns.py` again as its last step through `sudo` with `EDUBOTICS_REQUIRE_NETNS=1`, which turns a skip into a failure (proven locally: root passes; a sudo shim that drops to `nobody` fails with the requirement's sentence).
- **VB-06.** `access_log … if=$request_body`: proven in the real `nginx:1.27.5-alpine` image assembled like Dockerfile.web's final stage — CI's assertion step, now also sending a GET (403) and a 20 KB POST (413) and requiring exactly one `csp-report` line, passes on the new template and fails on the old with „an empty csp-report line"; locally (nginx 1.24) the old template wrote four empty lines (GET, 20 KB, empty POST, PUT), the new one none.

**Cost / accepted.** On a private repository under Free, Pro or Team, W2 and W3 on a merge (and every job of a tagged release) run without a person's approval; merging and tagging stay owner actions. A session holder on a Pi can still disturb the push (a forged key id makes it answer „verschiedene Schlüssel") or the token state shown, without reading the token.

### 2026-11-10 — audited token encryption and the Pi's cloud CORS

**Why.** Two loose ends of the 2026-11-10 Orange Pi fixes. (1) The SPA encrypts the student's Hugging Face token for the robot's key, and on a Pi's plain-HTTP page (no `crypto.subtle`) it did so with P-256, SHA-256, HMAC, HKDF and AES-256-GCM written by hand in `hfTokenCryptoPure.js`; the owner wanted the safest, most reliable solution, i.e. audited libraries. (2) KNOWN-ISSUES carried „noticed, not verified": every cloud call of a Pi's SPA but the login ticket needs a CORS preflight that `CORSMiddleware` answers only for an `ALLOWED_ORIGINS` entry, and a Pi's origin is whatever LAN address the school gave it.

**The encryption.** `@noble/curves`, `@noble/hashes` and `@noble/ciphers` 2.4.0 (Paul Miller; dependency-free, audited; the latest stable of each, published 2026-08-27), pinned exactly; lockfile integrity `sha512-P4/62zrgfH33CneE3Dn4WhJVA22YUU0eR51wKIan4NVRvwsA0YnPTwWGpNbpuacSujmSFLvyzpyuR30+fbq2Ew==` (curves), `sha512-X5XaVWZIBCT7HHZGm5I7ZQXDwLG+bGXuSrMQAW+7Zvl87h1kmc1ZB1VSRJcpUfoUrGQp4Fkoxm5kZ+Ms+aW+eA==` (hashes), `sha512-AnjFn0Jv92laAkvMrghlFZq4qQCIN/4DxFV/eooqtC2YTjB7kBeLMS2T9KJX4Dn+ZVXLOwK0lSgqDtx9gvxtiw==` (ciphers). The lockfile change is the three entries alone (npm 10.9 would also have dropped the `libc` fields a newer npm wrote; they were kept). `hfTokenSeal.js` wires them into the robot's unchanged scheme (`getSharedSecret(…).slice(1)` is the x coordinate; `hkdf(sha256, …)`; `gcm(key, iv, aad).encrypt`) and admits only an uncompressed robot point, noble checking that it lies on P-256. `hfTokenCryptoPure.js` and its test are deleted; the Python side is unchanged.
- *Noble on every page, not WebCrypto where it exists.* One implementation: the Pi's path, the one that matters, is then the path every Windows page runs too, and there is no second branch to keep equal. The cost is a lazy chunk load on Windows as well (local nginx, once per page).
- *A lazy chunk.* `hfTokenCrypto.js` rides the entry bundle (robotChannel → signOut), so it loads `hfTokenSeal.js` with a dynamic import (`loadTokenSeal`, a failed load not cached and answered `robot.sealUnavailable`, „… Bitte die Seite neu laden."). Measured with `npx vite build`: the noble code is only in `static/js/hfTokenSeal-*.js`, 49.90 kB (18.43 kB gzip); the entry chunk went from 2,057.74 kB (589.59 kB gzip, the hand-written module inside) to 2,053.04 kB (586.02 kB gzip). eslint's `no-restricted-imports` keeps every other file off `@noble/*`.
- *The proof moved from the primitives to the scheme.* The fixture now carries noble's random cases plus three known answers (a fixed ephemeral secret and iv); node:crypto (JS) and `cryptography` (Python) each recompute every known answer byte for byte, WebCrypto and the robot decrypt every case, and the ECDH step is held to RFC 5903 §8.1. `hfTokenSeal.lazy.test.js` fences the importers, the primitives' defining constants anywhere in `src/` and every `subtle.*` call.
- *Dependabot does not ignore noble* (the one exact npm pin it may move): a cryptography library's fixes must arrive, and the known answers judge a bump.

**The Pi's cloud CORS.** Measured first with the real app (httpx over `app.main`): from `Origin: http://192.168.1.50` with `authorization,content-type`, the preflights of `/me`, `/me/hf-token`, `/me/hf-token/reveal`, `/trainings/list`, `/datasets`, `/workflows`, `/me/group-members` and `/inference/sessions` all answered 400 „Disallowed CORS origin"; only `POST /pi/tickets` passed. Now `main.py::_ANY_ORIGIN_BEARER_ROUTES` lists exactly the 40 bearer calls the student build makes as (method, FastAPI template) pairs, and `edge.AnyOriginBearerCorsMiddleware` matches each template whole. After the change the same probe answers 204 with the star for every student route and still 400 for `/teacher/classrooms` and `/admin/teachers`; from `http://localhost` every answer is the old echo with its credentials header.
- *How the list was found.* A module graph from `src/index.js` without `WebApp.js` (the teacher web's root, rendered only when `REACT_APP_MODE=web`), the named imports of each service module, the member calls of a module imported as a namespace (`assetCommands` receives `workflowApi` injected as `api`), and every `apiRequest`/`fetch` path template, nested template literals included. Declared but uncalled (`PATCH /me`, `GET /trainings/{id}`, `DELETE /workflows/{id}`, `PATCH`/`DELETE /datasets/{id}`) stay off the list. The same reading is now `tests/test_pi_cloud_cors_lockstep.py`.
- *Listed origins pass untouched.* Answering their preflights with the star would have changed what the teacher web and a Windows page see; falling through keeps them byte for byte. A preflight for a method not on the list falls through too (it was a 405 for `/pi/tickets`), so the teacher web never meets a refusal the middleware invented.
- *No credentials to an unlisted origin, anywhere.* `CORSMiddleware` adds `Access-Control-Allow-Credentials: true` to its 400 and to every simple response even without an `Access-Control-Allow-Origin`; harmless to a browser, but the outer middleware now strips it from every answer to an unlisted origin.
- *The downside, priced.* Any website can now make a visitor's browser send preflighted requests with an invented `Authorization` header. It holds no victim's token (a browser never attaches one, and the API reads no cookie: an AST scan of `app/`), so it sends junk or its own token; `any_origin_cors_cases.py` floods `/me` from `https://evil.example` with 60 junk bearers (each a readable 401), the 61st is the German 429, a verified student behind the same address still gets 200 (VA-02), rotating junk meets the address's rate limit, and junk never fetches signing keys.

**Measured (Linux sandbox, CI's pinned Python 3.12 venv, pwsh on PATH).** Setup suite 2925 tests OK (9 skipped); pi_agent 709 OK; cloud API 1349 OK (`test_any_origin_cors` 21 cases and `pi_tickets_cases` in child interpreters); server pytest 3479 passed, 22 skipped (`test_hf_token_crypto.py` 13 passed, the byte-for-byte known answers among them); vitest 334 files, 5588 passed + 2 expected fail; eslint `--ext .js,.jsx --max-warnings 0` clean (and it refuses an `@noble/*` import outside `hfTokenSeal.js`); `npm run build` writes 214 packages into `third-party-licenses.txt`, the three `@noble/*` among them; `supabase_request_role_check.py --teeth-before 20261113120000` against a private PostgreSQL 16.15: 39 migrations, exactly the allowlist; gitleaks 8.28.0 over 1449 commits: no leaks. Mutation checks: removing the credentials stripping fails `any_origin_cors_cases`; dropping `("GET", "/me")` from the list fails the lockstep test.

### 2026-11-10 — deep security audit fixes, database and cloud API

**Why.** The deep security audit of 2026-11-10 (report SECURITY-AUDIT-DEEP, findings SA-01 … SA-22) found that RLS was the only fence between the request roles and the database: Supabase's default privileges granted every new public table, sequence and function to `anon` and `authenticated`, and 046, 047, 054 and 055 had each closed one PostgREST path after the fact (SA-10). Next to it: a PUBLIC Storage bucket `releases` with an upload policy for every signed-in user, created by hand in April 2026 and in no migration (SA-01); open sign-up with auto-confirm, so „signed-in user" meant anyone (SA-03); `PATCH /me` let a student set `hf_username = "EduBotics-Solutions"`, after which `/datasets/sync` listed the organisation's private datasets with the platform token into the student's registry, and a teacher's deletion of that student would have erased them with the organisation's write token (SA-08); no approval before production deploys (SA-13); `pg_stat_statements` readable by both request roles (SA-22). The owner extended the scope twice on 2026-11-10: reads default-deny too (keep only proven client reads), and `hf_username` only by proof with a deny-list that cannot drift.

**What changed.**
- **057 `request_role_default_deny`.** Everything revoked from PUBLIC, `anon`, `authenticated` on every public relation (table and column level), sequence and routine; two allowlists granted back from ONE file, `supabase/request_role_allowlist.json`, each entry with its proof. The read audit found exactly five client reads (the trainings SELECT of `useSupabaseTrainings` and the Realtime channels on trainings, datasets, workflows, tutorial_progress); the kept columns are their filter, primary-key and consumer columns plus what the read policies sub-select in users/classrooms/workgroups/workgroup_memberships (a policy's sub-select runs with the reader's privileges; found through `pg_depend`, closed transitively). Removed reads: `anon` lost every SELECT (13 tables and 34 trainings columns; nothing reads as anon) and the `rls_*` EXECUTE; `authenticated` lost the table-level SELECT on 13 tables (users' e-mails and names, teachers' notes, workflow versions, submissions, trajectories, the inference run log, the arm records …) in favour of 51 columns on 8 tables, and trainings narrowed from 34 to 23 columns (`training_params`, `cloud_job_id`, `cancel_attempted_at`, `cancel_attempts`, `log_url`, `managed`, `current_attempt`, `train_seconds_used`, `step_advanced_at`, `dataset_fps`, `unplaced_since` dropped: no client reads them; the GDPR export goes through the API). Plus: 027's workflow_versions INSERT policy dropped, default privileges revoked (schema public per owner, and globally the PUBLIC EXECUTE on functions), the storage policy dropped and the bucket made private when still there, `pg_stat_statements` revoked, and a self-check with probe objects.
- **058 `refuse_self_signup`.** A deferred constraint trigger on `public.users` refuses at COMMIT any account whose `auth.users.raw_app_meta_data` lacks `{"edubotics_provisioned": true}`; every server create path sends it (`services/provisioning.py`).
- **059 `hf_reserved_namespaces` + the SA-08 code.** PATCH /me refuses every body; sync, sweep and registration read anonymously and act on the PROVEN name only; the organisation and the platform token's own account (whoami at boot) are reserved everywhere, 059's triggers are the floor; deletion deletes only organisation models of the student's own trainings that nothing else names.
- **SA-01 code half.** `/version` serves `GUI_DOWNLOAD_URL` only as a release asset of `GUI_RELEASE_REPO` on github.com.
- **SA-13.** `environment: production` on the six production-writing jobs.
- **CI.** `ci.yml::migrations-replay` (job 26): PostgreSQL 16 by digest, a stub of Supabase's roles, every migration replayed, the request-role catalog compared with the JSON; `--teeth-before` proves it fails at 055.

**Decisions taken here, and why.**
- *A deferred trigger on `public.users`, not a trigger on `auth.users`.* Supabase Auth's admin create inserts `auth.users` and then UPDATEs `app_metadata` in the same transaction (read in GoTrue's `adminUserCreate`), so an immediate check would refuse the server's own accounts; and `auth.users` is Supabase's table, whose triggers a migration should not own. `handle_new_user` (which inserts `public.users`) runs inside the same transaction, so a deferred check on its row sees the final metadata.
- *PATCH /me refuses a clearing too.* No shipped client calls it (traced: the SPA's `meApi.js::patchMyHfUsername` is unused; the teacher web is the same codebase; the Pi agent calls only `GET /me`; the Windows GUI and the robot server never call the cloud's `/me`), discovery and deletion act only on the proven name, so a self-asserted leftover drives nothing, and a route that never writes cannot be raced or mis-validated.
- *Student-namespace repos are reported, not deleted.* The owner's rule was „the platform token never acts outside the organisation"; deleting with the student's own stored token is an owner decision (stopped and reported).
- *Reads kept by proof only.* Anything not provably read by a shipped client was removed; the residual risk is a client read missed by the audit — it fails loudly (42501) and is fixed by a migration plus an allowlist entry.

**Measured (PostgreSQL 16.15, the CI stub, every migration applied by psql; and `supabase db push --include-all` with CLI 2.122.0 on the same stub, 000 → 058).**
- Attacks before 057, refused after: a student's upload into `storage.objects` of the bucket `releases` (00000 before), `anon` TRUNCATE of a public table, `setval` on a sequence, EXECUTE of the jsonb CHECK helpers, a NEW table/function/sequence open to both roles; after 057 every one answers 42501.
- Reads kept under RLS after 057: a student's own and group trainings (2 rows), the teacher's (2), a classroom template workflow (1); every other column 42501.
- Assertion files at 059: 057 50 PASS (19 at 055, 23 after its rollback), 058 14 PASS + its one expected ERROR (1 at 057), 059 13 PASS (0 + 7 ERROR at 058); 052 348 (T2h by design), 053 12, 054 15, 055 35 (T5a by design); 040–050 print the same labels as at 055 except 049's T3 (by design). Each migration's apply → rollback → rollback → apply → apply cycle passes its self-check; the dumps after each rollback equal the dump before it (057 except the `pg_stat_statements` grants, which its rollback does not restore).
- `migrations-replay` locally: 38 migrations, 51 readable columns, 9 EXECUTE grants, no write; at 055 it fails.
- zizmor 1.25.2 `--min-severity low`: no findings (65 suppressed before SA-13, 63 after).

### 2026-11-10 — Orange Pi and edge security fixes (SA-05, SA-06, SA-11, SA-12, SA-21, the encrypted token relay)

**Why.** The deep security audit (2026-11-09/10) found that the Pi's new robot login still sent the student's Supabase access token over the school network in the clear (SA-06), that any robot session could factory-reset a Pi and receive the new setup code (SA-12), that Docker 27's rules let a LAN host route straight to a container past nginx and the login (SA-05), that a DNS-rebound page could read the Windows camera stream (SA-11), and that the GUI's `:8769` bridge took an Origin-less POST from any local process (SA-21). The student's Hugging Face token also still crossed the Pi LAN readable. **Owner decisions that bound the work:** no HTTPS on the Pi (a cloud-issued one-time ticket plus encryption instead); any EduBotics account may use a set-up Pi (no school binding; sign-up is closed separately); accepted residuals: an ACTIVE LAN attacker who rewrites the page the Pi serves, and a sniffable 15-minute robot-only session cookie.

**SA-06 — the one-time login ticket.** New cloud routes (`app/routes/pi_tickets.py`, the book in `app/services/pi_tickets.py`): `POST /pi/tickets` (any role; body `{"pi_id"}` read by hand) mints `secrets.token_urlsafe(32)`, valid 60 s, bound to the Pi, carrying the access token's `exp`; `POST /pi/tickets/redeem` (no auth, the ticket is the secret) spends it on every attempt and answers `{user_id, role, session_max_s}` (≤ 15 min, the token's remaining life at redeem), anything else one German 401. In memory, keyed by sha256; a blue-green deploy costs the browser one more mint. Rate limits: mint 30/min per user, redeem 600/min per address (a school's Pis share one NAT address). A Pi's SPA runs at a LAN origin `ALLOWED_ORIGINS` cannot list, so `POST /pi/tickets` alone answers any origin without credentials (`edge.AnyOriginBearerCorsMiddleware`, outside `CORSMiddleware`, which would refuse the preflight; safe because the route is bearer-authenticated and reads no cookie). The agent: `POST /auth/session` and `/auth/claim` take `{"ticket"}` in the body and redeem it (`pi_auth.redeem_with_cloud`, a no-redirect opener, the old outcome classes; the bearer path, `verify_with_cloud`, `bearer_token` and `jwt_exp` are gone); session TTL = `min(SESSION_TTL_S, session_max_s)`, floored at 30 s as before; VA-09's per-account cap keys on the redeemed `user_id`. Every Pi has a stable random `pi_id` (minted on first use, in `pi_auth.json`, public via `/auth/state`, forgotten by a factory reset and `--prepare-golden`). The SPA (`features/piAuth/piAuth.js`) mints with `credentials: 'omit'` and posts only the ticket; a test walks a probe, an exchange, a refresh, a claim and a sign-out and asserts no request to the Pi carries the token. VA-03 adapted: a token the cloud refuses at the mint, or a ticket the Pi refuses twice in a row, is not tried again until the token changes; the first ticket refusal is answered at once with one fresh ticket (the blue-green case); `rate_limited` and `cloud_unreachable` keep the 15 s back-off.

**The encrypted token relay.** The node holds an ephemeral P-256 key pair in memory (fresh every start) and advertises its public half on `/edubotics/hf_token_state` as three additive keys (`enc`, `kid`, `pub`). The SPA sends `enc1:<kid>.<client point>.<iv>.<ciphertext>` (ECDH → HKDF-SHA256 → AES-256-GCM, AAD = context + kid) in the existing `SetHFUser.token` field; the node decrypts (`_hf_token_from_wire`) and runs the unchanged decision; another key id is refused in German. An older robot refuses an `enc1:` value as a malformed token and writes nothing (`test_an_old_robot_refuses_an_encrypted_value_as_a_malformed_token` runs the pre-change decision helper on one). In Pi mode the SPA never sends a plain token. **A finding while building it:** `crypto.subtle` is a [SecureContext] API, and a Pi's page (plain HTTP at a LAN address) is not a secure context, so the WebCrypto design would have left a Pi — the one place it matters — with no way to encrypt (and, in Pi mode, no token at all). `hfTokenCryptoPure.js` computes the same scheme in plain JS (BigInt P-256 with point validation, SHA-256, HMAC, HKDF, AES-256-GCM; `getRandomValues` exists in every context) and runs wherever `crypto.subtle` is missing. Held against node:crypto (FIPS 180-4 and FIPS 197 vectors, every SHA-256 length 0–199, GCM for every plaintext length 0–70, ECDH both ways) and against WebCrypto end to end; the fixture the JS test writes carries both paths' cases and the robot's Python test decrypts every one. `cryptography==49.0.0` is pinned in the thin server Dockerfile (neither base image's pip metadata could be proven to carry it) and the [CLOUD] build gate proves a round trip. The scrubber covers `enc1:…`.

**SA-12 — maintenance by teachers and admins.** The route table (agent `/api/system/*`, after the public routes and the session gate):

| Route | Class | Who |
|---|---|---|
| `GET /`, `/health`, `/auth/state`, `/auth/check`, `/update/check`, `/update/status/<id>`, `/netzwerk-check` | public | anyone |
| `POST /auth/session`, `/auth/claim`, `/auth/logout` | login | anyone (claim: teacher/admin by the cloud's answer) |
| `POST /auth/setup-code` | setup code | loopback peer only |
| `GET /status`, `/cameras/scan`, `/cameras/preview`, `/protokoll`, `/roboter-studio/status` | lesson (read) | every session |
| `POST /scan-arms` | lesson | every session |
| `POST /cameras/roles`, `/cameras/preview/stop` | lesson | every session |
| `POST /phone/toggle` | lesson | every session |
| `POST /environment/start`, `/environment/stop` | lesson | every session |
| `POST /update` | lesson (the forced update a stale Pi needs, `PiUpdateGate`) | every session |
| `POST /roboter-studio/leader-disable`, `/roboter-studio/leader-enable` | lesson | every session |
| `POST /robot-type` | maintenance | teacher/admin session or loopback |
| `POST /factory-reset` | maintenance | teacher/admin session or loopback |

A student session gets a German 403 `role_not_allowed` (`AgentApp.maintenance_refusal`). The agent has no network or system-settings route. After a factory reset the new code goes to the teacher or admin who did it AND to the HDMI console (best effort, as at boot). The System tab hides the reset and freezes the robot type for a student session and says why.

**SA-05 — no routing past nginx.** The opi compose (and its byte-identical twin) no longer publishes `127.0.0.1:9090`/`:8080`; debugging is `docker exec` or a local override file. `pi_agent/firewall.py` builds (pure) and applies (idempotent) two rules in own chains: `DOCKER-USER` drops NEW packets to the ros_net subnet from a non-Docker interface that were not DNATed; `INPUT` drops packets to the ros_net gateway from anything but loopback or a Docker bridge. The agent applies them after the manager is up and every 60 s; a failure is one English log line. **Measured in a real kernel** (`tests/test_pi_firewall_netns.py`: three network namespaces, Docker 27's FORWARD/DOCKER/nat rules reproduced by hand, including the pre-28 ACCEPT for a loopback-bound publish): before, a laptop routing 172.28.0.0/24 via the Pi reached the container's :9090 and the agent on the gateway; after, both time out, while the DNATed published port, the container→agent path and the container's egress keep working; a second apply changes nothing; after a "Docker restart" that recreated `DOCKER-USER`, the next apply restores the jump. Not measured on a real Pi (rig gate SA05-R1 in `docs/KNOWN-ISSUES.md`).

**SA-11 — DNS rebinding.** The student `nginx.conf` gained a `default_server` that answers 444 to every name but `localhost`, `127.0.0.1`, `[::1]`, and the named server re-checks the exact form (`:80` or no port) for every location; the Pi template applies `$edubotics_host_is_own` server-wide (421). `tests/test_student_nginx_rebinding.py` runs both in a real nginx (1.24 here) with stub upstreams: a foreign Host gets nothing on every location (the camera stream included), our names work, `/rosbridge`'s Origin gate still answers first; run against the pre-fix configs the same tests fail in 56 cases. `datenNginx.test.js` reads the main server block and checks every server logs token-free.

**SA-21.** The `:8769` bridge refuses an empty Origin (every browser sends one on the SPA's cross-origin CORS-mode POST; a live-socket test and a source fence on the SPA's call). The `:5557` camera ingest stays open to local processes (no contained fix; `docs/KNOWN-ISSUES.md`).

**Noticed, not changed:** every other authenticated cloud call from a Pi's SPA (`/me`, `/me/hf-token/reveal`, trainings) needs a CORS preflight that only a listed origin passes; a Pi's LAN origin cannot be listed (`docs/KNOWN-ISSUES.md`, owner check).

### 2026-11-10 — wave-A verification fixes (VA-01 … VA-10, migration 056)

**Why.** An independent verification of launch-plan steps 2, 3, 8 and 12 (merged at `8cb7870a`, steps 4 and 5 at `3dbe094e`) filed ten findings: two P1, two P2, six P3. Every one was reproduced first (a failing test, or the verifier's own probe), then fixed, then shown passing.

**VA-01 (P1) — CI `secret-scan` was red.** gitleaks 8.28.0 (CI's pinned binary, sha256 `a65b5253…eb` checked) flagged RFC 6455's public sample `Sec-WebSocket-Key` ("the sample nonce", base64) in `tests/test_pi_login_nginx.py`, added by `7cf0a70d`. The test now builds it at run time (`_WEBSOCKET_SAMPLE_KEY`) and the old commit's fingerprint is in `.gitleaksignore`. Measured with CI's exact command over the full history: 1 leak before, 0 after (exit 0).

**VA-02 (P1) — the failed-authentication cap locked a school out.** Once a NAT address reached 60 failed authentications a minute, `edge.AuthFailureLimitMiddleware` refused EVERY bearer from it, valid ones included, for as long as one device kept sending about one junk bearer a second (refusals are not counted, so the window never drained). KNOWN-ISSUES' „up to a minute, which the per-IP rules already allowed" was wrong on both counts. Now an address over its budget still lets through a bearer that verifies against the cached keys (`edge._verifies_locally` → `jwt_auth.verified_subject`, no fetch); junk, forged, expired and wrong-audience tokens get the German 429; verified callers keep their per-user rate limits; `AUTH_VERIFY_MODE=remote` keeps the whole-address refusal (nothing verifies locally there). Reproduced with the verifier's uvicorn probe (a fake Supabase, one worker): before, a valid student behind the attacked NAT got 429 on every route; after, the same requests answer as an authenticated student (403 on a teacher route, 200 elsewhere) while junk from that address still gets 429. Ten new edge cases (`app/tests/edge_cases.py::FailedAuthenticationCapSparesVerifiedCallers`).

**VA-03 (P2) — the Pi SPA re-sent a rejected token every 2 s.** `ensurePiSession` exchanged on every rosbridge reconnect, so a tab whose token the cloud had rejected (an account deleted while the tab was open, a key rotation) cost the cloud a `GET /me` — counted against the school's NAT — every 2 s. The verifier's probe: 10 `ensurePiSession()` calls after a `token_rejected` sent 10 more `POST /auth/session`; now 0. `piAuth.js` remembers the rejected token in memory only and sends it never again until supabase-js delivers another (a new token is sent once); after `rate_limited` or `cloud_unreachable` the gate, a 401 and a probe wait out the 15 s error retry. `network` (the agent itself did not answer) keeps the fast retry: it costs the cloud nothing. Six new vitest cases.

**VA-04 (P2) — the admin's second factor did not protect the database.** The API refuses an `aal1` admin token on every admin route, but the RLS read policies decided "admin" from `users.role` alone; on a fresh replay an `aal1` admin read every users row (a student one). The inventory, taken from `pg_policies` and `pg_proc` on PostgreSQL 16 after 000 → 055 (not from memory): two policies call `public.rls_is_admin()` (users, classrooms), nine carry an inline `EXISTS (… role = 'admin')` (progress entries, workflows, workgroups, memberships, datasets, workflow versions, tutorial progress — seven of them in the Realtime publication — trajectories, submissions); `trainings` has no admin branch; no admin write policy exists; the SECURITY DEFINER functions that name admin are `rls_is_admin()` (anon, authenticated) and five service-role-only credit/quota functions. Migration 056 makes the helper require `auth.jwt() ->> 'aal' = 'aal2'` (same signature, still SECURITY DEFINER with `search_path = public`, 031's recursion rule) and turns the nine inline branches into `(SELECT public.rls_is_admin())` by `ALTER POLICY` — every other branch byte-for-byte as 024/034/040 wrote it, held by `tests/test_supabase_056.py`. A static import walk from `WebApp.js` (102 files) found no direct Supabase read in the teacher web, so no page changes. Measured on PostgreSQL 16 with a stub auth schema whose `auth.uid()`/`auth.jwt()` read the settings as Supabase's do: the new assertions print 20 PASS at 055 (16 FAIL: T1a, T1c, the eleven aal1 reads, the three shape checks) and 36 PASS after 056; the cycle 056 → rollback → rollback → 056 → 056 passes every self-check, and after the rollback `pg_dump -s` equals the dump at 055 apart from its random `\restrict` line; the 044, 046, 047, 053, 054 and 055 assertion files print the same labels with and without 056; 052's suite, run its header's way on a second cluster on port 5432 (seed at 051, then 052 → 055, with and without 056), prints 349 PASS both times. The boot schema probe is unchanged (not API-visible).

**VA-05 (P3) — a stray crash marker after a shutdown without a dataset.** `DataManager.end_for_shutdown`'s no-dataset branch ended the session like STOP but kept the marker the first record tick wrote, so every boot reported a crashed session that never recorded. It now clears it, as STOP's `_finalize_dataset` path does.

**VA-06 (P3) — the download cleaner could delete the next download's tmp.** The cleaner process of a stopped download waited only for the worker to exit; the next download of the same dataset could start in that window and write into the same deterministic `<target>.tmp_*`. The cleaner now notes the tmp's identity (device, inode, ctime) once the worker has ended, takes the dataset's stage lock the way `hub_sync.stage_lock` does (same 1 s bounded wait) and removes the tmp under it only while it is still that directory. Five new tests (one end to end through `_remove_after_exit` for the `new`, `keep` and `base` tmps); a mutation without the identity check fails the „made anew while it waited" test; 8 × 8 repeated runs of the cleaner tests green.

**VA-07 (P3) — Windows stopped the cameras before the containers.** „Umgebung stoppen" and closing the GUI stopped the camera bridge and the phone receiver first, so a running recording lost its sources and the server ended it by the source-stop rule (finalize AND an upload the stack then killed) instead of by step 8's shutdown finalize. Both paths now stop the `:8769` bridge, the window and the camera health poll, then the containers (inside `STACK_STOP_TIMEOUT_S`), then the bridge and the phone receiver. No concrete reason for the old order was found: the bridge is a client of the container's ingest port and only reconnects with a backoff; the arm scan already stopped the environment first. `TheRecordingSourcesOutliveTheContainers` runs both shipped methods against recording doubles.

**VA-08 (P3, docs) — merging to `main` is the production deploy.** W1, W2 and W3 fire on the merge by path, so the owner steps of §3c come before the merge. New `docs/deploy/MERGE-CHECKLIST.md` (the ES256 key, TOTP on, the password minimum, step 4's variables; the W2 → W3 window in which admin routes answer 403 `mfa_required` without a TOTP screen yet; the trust-on-first-use enrolment; checks and rollback). `DEPLOY.md`'s banner now calls only its undated sections historical and names the dated owner sections current.

**VA-09 (P3) — one account could evict every session on a Pi.** `pi_auth.AuthStore` kept the 512 newest sessions of everybody. `verify_with_cloud` now also returns the cloud's `GET /me` `id` (a UUID, else None), kept only as a hash; one account holds at most `MAX_SESSIONS_PER_ACCOUNT` (8) sessions and loses its own least recently USED one; at the global bound the least recently used session of the account holding the most goes. Residual (KNOWN-ISSUES): someone with many real accounts.

**VA-10 (P3, docs).** The old SPA reads the agent's 401 on `/status` as „Agent wird gestartet …" (only POST actions show the agent's `message`); the 054 rollback restores its grants as a set, not in their original order; the cloud API test command names PyJWT and the dummy `EDUBOTICS_HF_TOKEN_KEY`.

### 2026-11-09 — launch plan step 4: self-hosted teacher-web fonts, a CSP for the teacher web, legal links everywhere

**Why.** The launch audit's F-27 (the teacher web loaded Google Fonts at runtime, so every teacher's browser told Google its address), F-46's teacher-web half (no Content Security Policy while the Supabase session sits in localStorage) and P3.L8 (no surface links an Impressum, a privacy policy or terms; the texts themselves do not exist yet because the legal form is open).

**Fonts — how the files were made (reproducible; two runs byte-equal).**
- Source: the Google Fonts repository `google/fonts` at commit `5bb28733cec313b63fbd415b574b5ae35c8aa8b8` (`git ls-remote`, 2026-11-09), fetched from `raw.githubusercontent.com`:
  - `ofl/intertight/InterTight[wght].ttf` — Inter Tight Version 3.004 (upstream `rsms/inter-gf-tight` c194f94c), sha256 `b81b73dcb64df3c230cabade7df6c5773bf863233f24c9ee51087519f1f88b6f`; its `OFL.txt` (shipped verbatim as `public/fonts/OFL-InterTight.txt`) sha256 `50240ab035cf1b6b3307940235481d515c4b6de3ab1fa843dbe59e7892cb9d58`.
  - `ofl/jetbrainsmono/JetBrainsMono[wght].ttf` — JetBrains Mono Version 2.211, sha256 `48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda`; its `OFL.txt` (`OFL-JetBrainsMono.txt`) sha256 `b2fe5e8987594e9ffd1d2ca52a2f5d73eb8335243893c5d6254b5ad69269591d`.
- Tools: fonttools 4.60.1 + brotli 1.1.0, `SOURCE_DATE_EPOCH=1794182400` (a fixed `head.modified`; without it every run differs).
  1. `python -m fontTools.varLib.instancer "InterTight[wght].ttf" wght=400:800 -o it.ttf` and `… "JetBrainsMono[wght].ttf" wght=400:600 -o jbm.ttf` — exactly the weights the old Google link requested (Inter Tight 400–800, JetBrains Mono 400–600), normal style only.
  2. Per family and subset: `python -m fontTools.subset <in>.ttf --unicodes=<range> --layout-features='*' --flavor=woff2 --output-file=<name>-<subset>-wght-normal.woff2`, the two ranges being `index.css`'s own latin and latin-ext `unicode-range`s.
- Result (`public/fonts/`, pinned by size and sha256 in `sucher/__tests__/fonts.test.js`): `inter-tight-latin-wght-normal.woff2` 42 272 B `98a96c15…`, `inter-tight-latin-ext-wght-normal.woff2` 62 204 B `32e8a015…`, `jetbrains-mono-latin-wght-normal.woff2` 30 036 B `fd8ad85d…`, `jetbrains-mono-latin-ext-wght-normal.woff2` 10 144 B `5c59986e…`; all OpenType features kept (`tnum`, `case`, `zero`, the `cv`/`ss` sets).
- `public/fonts/web-fonts.css` declares the four faces; `WebApp.js::addWebFontsOnce` links it instead of `fonts.googleapis.com`. Kept a runtime link on purpose: measured, the student build's CSS and JS are then byte-identical to before (only the new public files differ; the student images carry ~145 KB of unused files). After `REACT_APP_MODE=web npm run build`, `grep -r` finds no `fonts.googleapis` and no `fonts.gstatic` (before: one). In the browser click-through both faces load from `/fonts/` and `document.fonts.check` answers true for both.

**A Google contact nobody had listed: Blockly's media.** Without a `media` option Blockly 12 loads its sprites, drag cursors and click sounds from its default media path on `blockly-demo.appspot.com`, in BOTH builds; the teacher web's template editor and the student editor contacted Google on every canvas. `public/blockly-media/` is now a byte-identical copy of the pinned package's media and the one inject passes `media: '/blockly-media/'`. Blockly also FETCHES its sounds where it cannot play them; they are now asked for only where `window.AudioContext` exists, which also stops the jsdom suite from fetching the remote files.

**CSP — design.**
- The policy is built at image build time from the same two URLs the bundle inlines (`scripts/csp-policy.mjs`), so it cannot name another API or Supabase project. The header name is a RUNTIME switch: `nginx.web.csp.envsh`, sourced by nginx:alpine's entrypoint (`/docker-entrypoint.d/18-…envsh`, before `20-envsubst-on-templates.sh`; the entrypoint's loop runs in one subshell, so the exports reach the templating script) exports `EDUBOTICS_CSP_HEADER` = `Content-Security-Policy-Report-Only` unless `EDUBOTICS_CSP_ENFORCE` is exactly `1`. The owner flips it without a code change or rebuild.
- Reports: `report-uri /csp-report`, logged by nginx itself. nginx fills `$request_body` only for a body it read, so the location proxies to a sink server on a unix socket that answers 204, and logs `csp-report <body>` JSON-escaped. Without a collector, „a week without reports" could not be checked: report-only violations would only reach each teacher's DevTools.
- Considered and rejected: a report endpoint on the cloud API (a public unauthenticated logging route, cross-origin, new rate and body rules); including the policy via a glob `include` (CI's `nginx -t` would then never see the directive); hardcoding the production hosts (the dev and CI stacks differ).

**CSP — measured.**
- The real `nginx:1.27.5-alpine` entrypoint (pulled through `mirror.gcr.io`), the template, envsh and policy mounted as `Dockerfile.web` installs them: `EDUBOTICS_CSP_ENFORCE` `""`, `0`, `true`, `yes`, `2`, `11` → report-only; `1` and `" 1 "` → enforced. An empty policy, one with `"`, one with `$` and a two-line one each stop the container (exit 1, a German-free `18-edubotics-csp: ERROR …` line). A SIGKILLed nginx restarts (the stale socket is removed). `/csp-report`: POST 204 and logged, GET 403, a 20 000-byte body 413, the 31st request in a burst 429.
- Click-through (Playwright 1.63 Chromium, headless, the policy ENFORCED; API and Supabase stubbed with routes; `securitypolicyviolation` events, console „Refused to …" lines and every request host collected): login card with the three legal links → teacher login → dashboard with the legal footer → a classroom → a student's progress, training history, hours history and programs drawer (the lazy CodeMirror `CodeViewer` chunk) → workgroups → templates (a Blockly canvas with the toolbox, flyout, trash and zoom sprites and the three sounds fetched from `/blockly-media/`) → logout; a new admin through TOTP enrolment (the QR code as Supabase's `data:` URI) to the admin dashboard; an admin with a factor through the challenge. **Zero violations, zero console CSP lines, zero page errors, no host but the page, the API and Supabase.** The same run in report-only mode: zero as well.
- Negative control on the same page: a `fetch` to another host, an inline `<script>`, an `<img>` from another host and a Google Fonts stylesheet each raise a violation; enforced, the inline script does not run; every report reaches the nginx log (4 lines enforced; 11 in report-only, where the stylesheet loads and its fonts are reported too).
- Why `'unsafe-inline'` and `data:` stay: the same click-through under `style-src 'self'; img-src 'self'` raised 57 `style-src-elem inline` violations (50 from the entry chunk, react-hot-toast's goober among them; 7 from Blockly and its plugins; none from CodeMirror, whose style modules use constructed stylesheets in Chromium) and 3 `img-src data` (the QR code, which then does not render, and Blockly's data icons).
- CI: `nginx-validate` renders the template through the shipped envsh in both modes and runs `nginx -t` (reproduced locally against Ubuntu's nginx 1.24 with a private `nginx.conf`); `teacher-web-build-validate` now also runs the built image and checks the header in both modes, the policy's hosts, a report reaching the log and that no file names a Google font host.

**Legal links — design.** Three Railway variables on the cloud API (`LEGAL_IMPRESSUM_URL`, `LEGAL_DATENSCHUTZ_URL`, `LEGAL_NUTZUNGSBEDINGUNGEN_URL`), validated at boot, served as additive keys of `/version`; every client re-validates and shows a link only while it is set.
- Boot refusal over a warning: a typo fails W2's `/health` gate while the old pod keeps serving (the `ALLOWED_ORIGINS` pattern); a warning would silently drop a legally required Impressum link.
- `/version` over a new endpoint: the GUI and the Pi agent already fetch it, it has no rate rule, its contract is pinned (`test_version.py`).
- CORS: the student SPA's origin (`http://localhost`) is in `ALLOWED_ORIGINS`, a Pi's (`http://<LAN address>`) cannot be. `/version` alone now answers `Access-Control-Allow-Origin: *` on GET/HEAD (`edge.PublicReadCorsMiddleware`, inside `CORSMiddleware`, which still echoes an allowed origin with its credentials header; proven with the real FastAPI stack: a Pi-like origin gets `*`, `http://localhost` its echo). The SPA's request carries no credentials and no custom header, so there is no preflight.
- Installer: nothing this round (compiled at release time; see `docs/KNOWN-ISSUES.md`).

**The image.** `Dockerfile.web` was built here with only its two npm steps replaced by the host build of the same commit and env (npm inside the build container could not finish against this sandbox's network, before and after this change); every other line ran verbatim, the build printed the policy, and CI's two teacher-web steps (the bundle needles and the new header/report/font check) passed against the image, extracted from `ci.yml` and run under `bash -eo pipefail`.

**Not verified here:** the npm half of `Dockerfile.web` (unchanged by this step; CI runs it); the tkinter row (no tkinter in this sandbox: the GUI half is covered by deps-free source and unit tests only); a real Railway deploy, real Supabase MFA, Firefox and Safari (the click-through is Chromium only). Spec: `docs/plans/2026-11-11-fonts-csp-legal.md` (throwaway).

### 2026-11-09 — deletion requests are carried out, the export is complete, `users` is default-deny (launch plan step 5)

**Why.** Three findings of the launch audit. **F-25**: a student's `POST /me/delete` wrote `users.deletion_requested_at` and nothing ever read it — no sweeper, no list, no surface; the route's own comment said „NOTHING DRAINS THIS QUEUE". A child's Art. 17 request could not be carried out within Art. 12(3)'s month because nobody saw it. **F-57**: the column was student-writable through PostgREST (044's guard named five columns), so a student could clear or back-date their own request, and `username`, `full_name`, `email`, `created_by`, both vision-quota columns and `created_at` were writable too. **F-56**: `/me/export` missed `workflow_trajectories` (Open risk R12), `workflow_submissions`, `inference_sessions`/`inference_runs`, the stored token's metadata and the Supabase Auth record, and read five tables with `select("*")`.

**Owner decision: the teacher confirms.** The teacher of the student's classroom lists the open requests (`GET /teacher/deletion-requests`, oldest first, with the deadline) and confirms one in a German dialog (`POST /teacher/deletion-requests/{id}/confirm`), which runs the existing full deletion: `delete_student`'s body moved, unchanged, into `erase_student_account` (same order — enumerate read-only, 503 on an unreadable registry, `delete_user`, then the HF erasure — and the same five outcomes), and `delete_student` keeps its assert and calls it. Decisions taken here, with their reasons:
- **The admin may confirm too** (`/admin/deletion-requests`): a teacher who left, a deleted classroom (the student keeps `classroom_id = NULL` and no teacher can ever confirm) and a teacher's own request would otherwise strand a request past the deadline. The admin route deletes only users WITH an open request, so it is not a general delete; admin sessions are aal2 and logged (Step 2).
- **No decline.** Art. 17(3)'s exceptions are a legal judgment, not a teacher's button; a mistaken request is withdrawn by the student (`POST /me/delete/withdraw`, own row, service role), and the account stays fully usable until the confirmation.
- **The first request time is kept** (a conditional write): asking again must not move the deadline.
- **The confirm refuses a withdrawn request (409)**: a student may withdraw while the teacher's dialog is open. The remaining window (the read-only enumeration before `delete_user`) is milliseconds and recorded as a residual.
- **The deadline is one calendar month, clamped** (`deletion_requests.one_month_after`, the counting of Regulation 1182/71 Art. 3(2)(c)), computed once in the API and only shown by the pages.
- The student SPA shows an open request above every page with „Antrag zurückziehen". There is still no button that FILES a request (non-goal: the owner decides self-service vs. via the teacher).

**055, first as a guard, then default-deny.** The first version widened 044's rule 1 to the whole row (`NEW IS DISTINCT FROM OLD`) and kept the UPDATE grant and the own-row policy. The coordinator preferred 046's default-deny if no legitimate request-role writer exists, and the audit found none: the SPA's only PostgREST table call is the trainings SELECT; every API writer is service-role; every SQL writer of `users` is SECURITY DEFINER (`adjust_student_credits` ×2, the three vision-quota functions, `store_user_hf_credential` in 042/045, `handle_new_user`'s INSERT); no SECURITY INVOKER function or caller-run trigger writes it; the ON DELETE SET NULL actions run as the table owner (proven by T21: a request-role delete of the creator nulls `created_by` with no privilege and the guard in place). So 055 revokes INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES and TRIGGER from `anon` and `authenticated` (table AND column level: a column grant survives a table revoke), drops „Users update own profile", keeps SELECT and service_role, and aborts if `has_table_privilege`/`has_column_privilege` still answers true. The whole-row guard stays as defense in depth (T20 grants UPDATE back in a rolled-back transaction: the guard refuses a change and lets a no-op through); rule 2 (P0044) binds the service role too and is unchanged. The vision-quota columns have no reader (`test_supabase_055.py` keeps it that way; the export's column list is the one sanctioned mention).

**Measured, not assumed** (PostgreSQL 16, stub Supabase roles with Supabase's default privileges, a stub auth schema and the realtime publication; a fresh cluster of its own):
- 000 → 054 by psql, then 055: „055 self-check passed"; the 055 assertions print **36 PASS, 0 FAIL, 0 ERROR**; against 054 or after the rollback **18 PASS, 18 FAIL** (the refused writes go through). Also 000 → 055 by `supabase db push --include-all` 2.122.0 (W1's command): 35 ledger rows, 36 PASS.
- Cycle 055 → rollback → rollback → 055 → 055: every self-check passes, 36 PASS after each apply, and after the rollback `pg_dump -s` equals the dump at 054 byte for byte.
- Every assertion file at 054 and at 055 prints the same labels except 044's T7 and T8 (by design; 13 PASS, FAIL T7/T8/T15 after 055, its header says so). 052's suite, run its header's way with 053–055 before it, prints **349 PASS** with and without 055.
- Mutations of 055 abort in the self-check: the guard made SECURITY DEFINER, rule 1 narrowed back to a column list, the policy kept, `GRANT UPDATE ON public.users TO PUBLIC` beforehand. A column grant beforehand is revoked by the column loop and passes. A role granted UPDATE and made a member of `authenticated` does not trip the check: `authenticated` is NOINHERIT, so the privilege is not usable without `SET ROLE`, which PostgREST never issues.

**The export** names its columns everywhere (`test_me_export.py` compares each list with its table's columns from the replayed schema minus the credentials, and AST-checks every `.select(...)`), reads only the caller's rows by the JWT's id, and adds `workflow_trajectories`, `workflow_submissions`, `inference_sessions` (never the token hash, connection id, Modal session id or sealed edge token), `inference_runs`, `hf_credential` (name, kind, timestamps; never ciphertext, fingerprint or hint), `credit_account` (no funding-teacher id), `auth_account` (best effort with a German note) and the full profile row; `workflow_versions` carries `saved_by_me` instead of a sibling's id. `test_hf_token_route.py`'s fence „the export never reads the credentials table" became „it reads only the metadata columns". Progress notes about the student were already exported (theirs, their classroom's, their groups'); checkpoint manifests stay out (technical data about a model, not about a person).

**Tests**: cloud API 1277 OK (`test_deletion_requests.py` 25, `test_me_export.py` +7, the 048 file-order and the credentials-table fences updated); setup suite 2836 OK (skipped=9, with pwsh and `EDUBOTICS_REQUIRE_JAVAC=1`), gaining `test_supabase_055.py` (12), with `test_supabase_054.py` and `test_credit_ledger_sql.py` moved past 055; React 326 files / 5486 passed + 2 expected-fail (new: `deletionRequest.test.js`, `DeletionRequestList.test.jsx`, `DeletionRequestNotice.test.jsx`, `TeacherDashboard.deletionRequests.test.jsx`, `AdminDashboard.deletionRequests.test.jsx`), eslint clean, both production builds (the teacher routes only in the web bundle, the withdrawal only in the student bundle).

### 2026-11-09 — a recording session survives an environment stop (launch plan step 8)

**Why.** „Umgebung stoppen" (or any orderly end of the node) during a recording lost every episode the session had saved (KNOWN-ISSUES M2, confirmed by running: after `s6-svc -d` with 2 saved episodes `info.json` said 2, the data parquet was unreadable, `meta/episodes` absent, stray `tmp*/…_streaming.mp4`, and the next Start of that task was refused). `main()`'s `finally` never finalized.

**How the signal really travelled (read from the pinned sources, not assumed):**
- `docker stop`/`compose stop|down` → SIGTERM to PID 1, s6-svscan (s6-overlay 3.2.1.0). Stage 3 runs `s6-rc -bda change`, which brings a longrun down with `s6-svc -dwD` (no timeout unless `timeout-down`) and its **down-signal, SIGTERM by default**, to the supervised process: `ros2 launch`, which the run script `exec`s.
- Jazzy's `launch` (`launch_service.py::_on_sigterm`) answers SIGTERM by cancelling its own task and exiting, logging „using SIGTERM can result in orphaned processes": the children are never signalled. The node then got SIGTERM only from the upstream finish script's `kill -TERM -<pgid>`, with its stdout pipe already broken (a `print` would raise BrokenPipeError); s6-supervise kills a finish script after 5 s (`timeout-finish` default, `s6-supervise.c`), stage 3 then `kill -TERM -1`, `S6_KILL_GRACETIME` 3 s, `kill -KILL -1`; docker's own SIGKILL at 10 s.
- rclpy jazzy (`signal_handler.cpp`) installs SIGINT and SIGTERM handlers that chain to the previous handler unless it is SIG_DFL/SIG_IGN and shut every context down from a deferred thread; `MultiThreadedExecutor.spin()` then returns. Python's own SIGINT handler is not SIG_DFL, so SIGINT also raised KeyboardInterrupt in the main thread.
- On SIGINT, `launch` shuts down in order and, when non-interactive (`ros2 launch -n` defaults to `not sys.stdin.isatty()`; s6-linux-init resets stdin to /dev/null), sends SIGINT to every child, SIGTERM after each process's `sigterm_timeout`, SIGKILL after `sigkill_timeout` more (`execute_local.py`, defaults 5 + 5 s).

**Measured, not assumed** (LeRobot 0.5.1 in a private venv, CPU torch, two 480×640 cameras, 30 fps, streaming h264, a 4-vCPU x86 host):
- `save_episode` 0.25 s, growing with the concatenated video chunk to 0.83 s at 8 episodes (313 MB of video); the official discard of a running take (`clear_episode_buffer`) 1.04 s; `finalize()` 8 ms; the dataset then loads in 0.13 s.
- A SIGKILL after 2 saved episodes: with `metadata_buffer_size` 10 the data parquet is unreadable (ArrowInvalid) and `meta/episodes` absent; with 1 the episodes parquet exists but is unreadable too. Both of LeRobot's ParquetWriters stay open across episodes and write their footer only on close, so a smaller buffer gains nothing for a hard crash. **Decision: keep the default 10.**
- The new smoke scenarios against the real writer, with stand-in ROS packages whose rclpy reproduces the chaining above: signal → child exit 1.07 s, of it the finalize 1.03 s; without the finalize both scenarios fail exactly like M2 (unreadable dataset, marker kept, stray streaming temp files, the next session's dataset init refused). Without `os._exit` at the child's end LeRobot's `__del__` safety net had finalized at interpreter teardown and hidden the defect — the node cannot rely on that.
- Python 3.12's `Thread.join` mis-marks a still-running thread stopped when a KeyboardInterrupt lands inside it (its bpo-45274 handling releases the worker's own tstate lock); the helper's bounded wait is an `Event`, not a join.

**What changed:**
- `DataManager.end_for_shutdown` (D5 + F3 unchanged: a latched save counted, the running take discarded, finalize, nothing uploaded, the marker cleared only on success; without a dataset a Start's wait ends like STOP; a finalized session is left alone); its own `_dataset_finalized` flag, never LeRobot's private one.
- `data_processing/recording_shutdown.py` (stdlib): the bounded run on a daemon thread (`SHUTDOWN_FINALIZE_WAIT_S` 30 s), EPIPE-tolerant stdout/stderr.
- The node: `_finalize_recording_on_shutdown` in `main()`'s `finally` right after the Cloud-Inferenz bye (which stays first, pinned by `test_cloud_inference_node.py`) and before the sensor supervisor's `os._exit(70)`; gated on the DataManager (a collision clears `on_recording` while the session lives); `main()` sets SIGINT to SIG_DFL before `rclpy.init`.
- The chain: the thin Dockerfile writes `SIGINT` to `/etc/s6-overlay/s6-rc.d/physical_ai_server/down-signal` (asserted at build); the node's launch `sigterm_timeout` 10 / `sigkill_timeout` 30; `stop_grace_period: 50s` on physical_ai_server (student, opi, twin); GUI `STACK_STOP_TIMEOUT_S` and Pi `ROBOT_TIER_STOP_TIMEOUT_S` 60 → 120 s (compose stops the services one after another; on the Pi a timed-out stop is followed by `rm -f`).
- Tests: the FSM and D14 suites, `test/test_recording_shutdown.py`, `test_sensor_executor.py`, `tests/test_recording_stop_budget.py`, and the smoke scenarios `shutdown_sigint_after_two_episodes` / `shutdown_sigterm_after_two_episodes`.

**Not verified here:** the real images (not buildable here; the smoke scenarios first run in `docker-publish.yml::smoke-test`), real rclpy and launch processes, a rig, a Pi. Spec: `docs/plans/2026-11-10-recording-survives-stop.md` (throwaway).

### 2026-11-09 — Step 2 of the launch plan: the cloud API hardened (local token check, admin TOTP, password rule, edge)

**Why.** The audit before launch found that one uvicorn worker could be stalled by anyone: `auth.get_current_user` was `async` but called `get_supabase().auth.get_user(token)` (a network round trip to Supabase Auth) synchronously on the event loop for every request, and about 54 `async def` route handlers (9 admin, 28 teacher, 8 me, 11 workgroups, plus training) called Supabase synchronously too. A flood of fake `x.y.z` tokens therefore stalled every request and every background loop. The rate limiter keyed its per-user buckets on `sha256(unverified token)`, so a rotating fake token got a fresh bucket each time, and `_client_ip` trusted the LEFT-most `X-Forwarded-For` entry, which the client writes. Passwords could be 6 characters, and an admin needed nothing beyond a password. Owner decisions, binding: check the login locally; 12 characters for teachers and admins, 8 for students (new and reset passwords; existing ones keep working); TOTP required for admins only; a 1 MB body cap and no chunked bodies; the client address from the right-most XFF entry with a configurable hop count; accepted: a signed-out token stays valid until it expires (≤ 1 h).

**Measured, not assumed:**
- PyJWT 2.15.1 (released 2026-09-28): an ES256 verify costs 109 µs on this sandbox; a garbage header is refused in 1 µs.
- Load test (uvicorn, one worker, a stand-in Supabase on localhost serving the JWKS and a `users` row; every token random; 30 s at 200 rps against `GET /teacher/classrooms`, `/health` and `/version` probed every 50 ms each):
  - one address, garbage tokens: 60 × 401, then 5 940 × 429 (the failed-authentication cap); `/health` p50 3.3 / p99 10.8 / max 66 ms, `/version` p99 9.6 ms;
  - a fresh `X-Forwarded-For` per request (every request runs the whole token check, the cap never fires): 6 000 × 401; `/health` p99 11.7 ms, `/version` p99 10.5 ms;
  - a fresh address and a well-formed ES256 header naming a random `kid` per request (the refetch path): 6 000 × 401, the JWKS fetched twice in 30 s (boot + one refetch after the back-off); `/health` p99 14.3 ms, `/version` p99 14.5 ms.
  - The code before this change (1a8adba2) with Supabase Auth's `/user` emulated at 80 ms: at only 50 rps for 10 s, `/health` p50 1.2 s / p99 5.4 s and `/version` p99 5.5 s; 238 of the 500 flood requests timed out after 30 s.
- `app/tests/test_event_loop_not_blocked.py`'s fixed point finds 202 blocking calls on the event loop in the request path before this change and 0 after.
- Railway's header contract is NOT documented; community staff answers contradict each other (the edge appends to XFF and only the right-most entry is trustworthy / the edge overwrites XFF / use `X-Real-IP`). The right-most entry is the client in both XFF readings; the owner's curl check decides.

**What changed:**
- `services/jwt_auth.py` (new): the local check against `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`; `auth.py` rewritten around it (`CurrentUser`, the profile read off the loop, 401 `ACCOUNT_GONE_DE` for a deleted account, 503 `auth_unavailable`, the `aal2` admin rule with `mfa_required`, the `EDUBOTICS_ADMIN_SESSION` log line). `AUTH_VERIFY_MODE=remote` is the rollback.
- 54 await-free route handlers became plain `def`; the async ones (training start/continue/list/get, the legacy reconciler, `/me/delete`, `stop_actions`, the two teacher stop routes) offload their Supabase calls.
- `app/edge.py` (new): the middleware moved out of `main.py` (testable without every router); per-user rate-limit key = the verified `sub`; the failed-authentication cap (60 401s a minute per address → German 429); a 1 MB body cap on every route; no `Transfer-Encoding` on any body method; `client_ip_from` with `TRUSTED_PROXY_HOPS`.
- `services/passwords.py` (new) + the four password routes + `bootstrap_admin.py` + the teacher web's `utils/passwordRules.js` and three forms; `tests/test_password_rule_lockstep.py`.
- Teacher web: `components/admin/AdminMfaGate.jsx` (enrolment / challenge), `features/auth/mfaRequired.js`, `apiClient` carries `err.code`.
- `PyJWT[crypto]==2.15.1` in `requirements.txt`, both ci.yml installs and Dependabot's patch-only API stack (`tests/test_ci_supply_chain_pins.py::API_STACK`).

**Owner actions left open** (`docs/deploy/DEPLOY.md` §3c): confirm the project's CURRENT JWT signing key is the ES256 key before the deploy (else `AUTH_VERIFY_MODE=remote` until it is); Supabase Auth: TOTP enabled, the project's minimum password length 8, leaked-password protection if the plan has it; the curl check of the client address; the admin's enrolment at the first login.

### 2026-11-09 — a real login for the Orange Pi (Step 3)

**Why.** Until now anyone on a school network could drive a Pi's arm, watch its cameras, read its datasets and factory-reset it through port 80: the only protection was an Origin gate, which stops a browser page but not `curl`/`wscat` (measured 2026-08-08, recorded as the accepted residual „the answer is the VLAN guide"). The launch needs every browser↔robot transport behind an EduBotics account.

**Owner decisions (binding):** (1) full login protection before launch: `/rosbridge`, `/video/stream`, `/daten-api/` (its link tokens kept) and `/api/system/*` need a robot session; (2) any signed-in EduBotics account of any role may use any Pi it can reach once it is set up, the System page included; (3) a fresh Pi is unclaimed and protected by a one-time setup code, claimed by a teacher or admin, spent by the claim, renewed by a factory reset; (4) no HTTPS at launch — a random, HttpOnly, SameSite=Strict, Path=/ cookie, short-lived, and the separate network segment a written launch condition; (5) mutating agent routes refuse an empty Origin unless the peer is loopback, and a factory reset needs a typed confirmation.

**Design choices and why:**
- The pi_agent mints the session (`pi_agent/pi_auth.py`) after asking the cloud's existing `GET /me` with the browser's own Supabase token (proves the token, names the role) — no cloud change, no crypto in the stdlib-only agent. The token is never stored or logged; the /me call refuses redirects so a captive portal never receives it.
- Sessions in memory only: a restart logs everyone out and the SPA re-exchanges silently with its Supabase token. Persisting them would have bought at most the 15-minute window offline.
- nginx `auth_request` to the agent's `/auth/check` gates the three transports; the AGENT gates `/api/system` itself, because a LAN host can add a route to the ros_net gateway IP and reach the agent's gateway listener without nginx (INPUT traffic, outside Docker's FORWARD DROP).
- The setup code is stored only as a PBKDF2 hash, so it is shown only when minted: by setup.sh after the label, by the root-only CLI `python3 -m pi_agent.setup_code` (loopback-only agent route), by the boot mint of an unclaimed Pi on the HDMI console, and once in the factory-reset answer. Never in a log: the first-boot script's output goes to the journal, so it only deletes `pi_auth.json`.

**Measured, not assumed:**
- The shipped opi template in a real nginx 1.24 (apt, `--with-http_auth_request_module`) with the REAL agent handler as its upstream and stub upstreams: 401 without a cookie on all three transports (a websocket handshake included), 200 with one, the cookie never reaches the robot nor the access log, `/rosbridge`'s Host/Origin refusals and the Daten `limit_except` still answer first (403), the agent down → 500, an agent from before the login (404 on `/auth/check`) → 500, and the agent's probe reads the shipped config as `enforced` and the template without its `auth_request` lines as `open` (`tests/test_pi_login_nginx.py`). `nginx -t` on the envsubst-rendered template as CI does it: clean.
- The written acceptance on that harness: `POST /api/system/environment/stop` without Origin → 403, with a forged own-address Origin and no session → 401, nothing stopped.
- In the field order of an update the NEW agent runs beside the OLD manager (the old agent pulls its own tag, the new agent pulls the new images after its restart); hence the agent measures nginx instead of trusting an image tag (a manual `EDUBOTICS_IMAGE_TAG` pin would defeat a tag comparison).

**What changed:** `pi_agent/pi_auth.py`, `pi_agent/setup_code.py`, the agent's router (public routes, session gate, loopback trust, empty-Origin rule), `/auth/*`, the factory reset, the login guard and the start gate; `setup.sh` (`print_setup_code`, `--prepare-golden`) and the first-boot script; `nginx.opi.conf.template`; the SPA's `features/piAuth`, the rosbridge connect gate, the login gate's `piLogin`/`claim`, `PiClaimScreen`, `PiLoginNotice`, the sign-out's last step, `PiUpdateGate`'s arming, the typed reset confirmation and the 401 handling of every agent/Daten fetch. Not changed: the Windows stack (its nginx, GUI and bridge), the cloud API, the self-repaired system files (no unit, udev rule or compose byte changed, so no fielded Pi renews anything).

**Owner steps:** the runbook's „Anmeldung" section (claim every fielded Pi after the update; the IT sheet's launch condition).

### 2026-11-09 — launch step 12: technical-debt clean-up

**Why.** Six known debts closed before the launch, each with a measurement, none of them a behaviour change for a student. Stacked on the Jetson retirement (migrations through 053).

- **The baseline replays.** The squashed baseline's migration-005 body renamed `trainings.runpod_job_id` to `cloud_job_id` after a `CREATE TABLE` that already declares `cloud_job_id`, so the file failed on a fresh database and every hand-run assertion since 040 carried a hand patch in its header. The rename now runs inside a `DO` block only while the old column exists. Measured: 000 → 053 apply unpatched on PostgreSQL 16.15 (stub Supabase roles, auth schema, publication) by psql and through `supabase db push` 2.122.0 (W1's pin, the npm package's binary, integrity checked), and 053's assertions print 12 PASS on it. Why editing an applied migration is safe: the CLI's ledger is `supabase_migrations.schema_migrations(version, name, statements)`, `db push` reconciles local files against it by version string (`findPendingMigrations`) and reads a file only to apply it; run against a ledger whose baseline row `migration repair` wrote from the ORIGINAL file, the guarded file answered „Remote database is up to date." to `db push`, `--include-all` and `--dry-run`, and the ledger stayed byte-identical.
- **Migration 054, the advisor clean-up.** The security advisor listed `credit_ledger_immutable()` and `trainings_guard_credit_columns()` (052) as the only public plpgsql/sql functions without a fixed search_path (a fresh 000 → 053 replay confirms it), and `prune_workflow_trajectories()` (034) / `prune_workflow_submissions()` (040) as SECURITY DEFINER functions anon and authenticated could execute (PostgreSQL's PUBLIC default plus Supabase's default grants). 054 changes them by `ALTER FUNCTION … SET search_path = public` and `REVOKE EXECUTE … FROM PUBLIC, anon, authenticated` only, so every body, OID and trigger binding stays (`md5(prosrc)` pinned in the assertions). Measured on the same PostgreSQL 16: 054's assertions 15 PASS (a role holding no EXECUTE still fires both prune caps: 17 recordings leave 16, 9 submissions leave 8, the oldest gone); 052's full assertion file 349 PASS both without 054 and after 053 + 054, its two-session races included (dblink pointed at the local cluster through `race_password`, since libpq keeps the last of a repeated keyword); 053's 12 PASS with and without; apply → rollback → rollback → apply → apply passes every self-check, and after the rollback `pg_dump -s` equals the dump at 053 (the rollback re-grants service_role last so the GRANT order is the original one); `supabase db push` 2.122.0 applies 054 on the CLI-built database. The boot schema probe is unchanged: no API-visible shape moved.
- **The cloud API on Python 3.12, digest-pinned.** Railway built `python:3.11-slim` (a floating tag) while CI ran the API's suite on 3.12 and W2's import probe on 3.11. The Dockerfile now builds on `python:3.12.14-slim@sha256:2f17…06a9` (the trainer's base; the index digest read anonymously through mirror.gcr.io, its linux/amd64 config says `PYTHON_VERSION=3.12.14`), and W2's probe job sets up 3.12. Measured: `requirements.txt` installs into a fresh 3.12.3 venv and `from app import main` passes with W2's dummy env (97 routes, as on 3.11); in a chroot of that exact image's layers (each verified by digest) the requirements install into its own Python 3.12.14, the same probe passes, and uvicorn with the Dockerfile's command and every background loop off answers `/health` 200. No requirement pin had to move.
- **Two flaky server tests, and the product race behind one of them.** Each test was run 30 times in a fresh pytest process, idle and beside four CPU burners (nproc = 4), Python 3.12. `test_a_dead_parent_ends_the_worker`: 24/30 before (the failure said 2.31 s > 2.0 s). Root cause in the test: `os.kill(pid, 0)` also answers for a zombie, and an exited orphan waits for PID 1 or a subreaper to reap it (this sandbox's init: 1.43–1.49 s, measured), so a worker that ended in about 0.5 s read as running; `_running` now reads the process state. That made the test honest, and under load it then failed 1 of 30 on `assert not tmp.exists()`: the orphaned (or slot-changed) worker rmtree'd its tmp while snapshot_download's writer threads were still filling it, so a partial `<name>.tmp_sync` survived. A standalone race with eight writers left the tmp in 200 of 200 trials, and 182 of 200 when the rmtree was repeated until the tmp was gone, so retrying is no fix. `download_worker._remove_after_exit` starts a cleaner process of its own session that waits until the worker has ended (gone or a zombie: no writer thread left) and removes the tmp then; the in-process rmtree is only its fallback. New test `test_the_tmp_goes_although_the_writers_run_until_the_exit` fails against the old exit path (mutant caught). After: dead-parent 30/30 idle and 30/30 loaded, the changed-slot test 30/30 loaded, the race test 30/30 loaded. `test_another_threads_later_find_failure_does_not_erase_this_threads_reason`: 26/30 idle and 28/30 loaded before; its last check read a reason a PREVIOUS short-lived thread had stored, so it passed only when CPython handed the next thread the same ident (1993 of 2000 back-to-back pairs idle, 1185 of 2000 while other threads started and ended). Both calls now run in one long-lived helper thread (what a hat thread is for a run); 30/30 idle and 30/30 loaded after. The product key is sound: a run's hat threads live as long as its ctx.
- **A third flaky server test, found by the pinned-stack run.** `test_daten_http_server.py::test_tokens_bad_expired_and_of_the_wrong_scope` „tampered" a link token by replacing its last character with `A`; the signature's last character is uniform over 64 and the payload carries the expiry, so in about 1 run of 64 the tampered token WAS the token and the sidecar rightly answered 200 (seen once in the full suite; over 20000 minted tokens the old tamper was a no-op 303 times, 1.51 %). It now flips to `B` when the token already ends in `A`: 0 of 20000.
- **A React test that starved under load: the variable cap.** `workshopSlice.variables.test.js` › „a runaway 1000-name loop stays capped at 256" timed out at 5 s in a loaded full vitest run (reported by the step-2 run; 1.35–1.50 s alone here, its counters twin 1.13–1.28 s). Each dispatch past the cap scanned the 256-entry map through the Immer draft for the oldest `ts`, so Immer created and finalized a proxy per entry; a runaway program's `[VAR:]`/`[CNT:]` stream paid that per message in the browser too. `workshopSlice.js::oldestKeyOf` reads a plain snapshot (`current()`, the base object at every call site): for the same 1000 names counters 0.56–0.66 s, variables 1.05–1.18 s (the rest is Immer copying the 256-entry map and its history per dispatch, inherent to keeping them in Redux). The tests dispatched 1000 names where 556 prove the same (every original entry and 44 of their replacements evicted) and now also check WHICH 256 names survive and that the history map follows: ~0.45 s and ~0.3 s alone. Three whole-suite runs afterwards (313 files, 5385 passed + 2 expected-fail each; the second beside the server and setup suites): the two tests took 502/298, 870/560 and 457/247 ms.
- **CI's test stack pinned.** `ci.yml::python-tests` installed pip, pyyaml, pytest, numpy and opencv-contrib-python-headless without a version; on 2026-11-09 they resolved to pip 26.3, PyYAML 6.0.3, pytest 9.2.0, numpy 2.5.4 and opencv 5.0.0.93, while the server image ships numpy 1.26.4 and opencv-contrib-python 4.10.0.84. They are pinned to exactly those (numpy and opencv to the image's), `test_ci_supply_chain_pins.py::PythonTestsPinsEveryPackage` fails any unpinned package and any drift from the server Dockerfile (six mutations, each caught), and Dependabot ignores the two lockstep pins like pyarrow and av. A Python 3.12 venv built with exactly those install lines (`pip check` clean) runs every python-tests suite: setup 2782 (9 skipped, as on CI) once `test_trainer_image_shape` found the install line by its pins rather than the old unpinned text, cloud API 1199, pi_agent 594, modal_inference 117 + 1 skipped, server 3424 passed / 19 skipped / 1 failed — the token-tamper flake above, not the pins.
- **`jspdf` removed from the React app.** 2.5.2 (known advisories) had no importer: no `jspdf`/`jsPDF` in `src/`, `scripts/`, `index.html` or the Vite config, and before the change the built bundle carried the name only as text of the inlined `package.json`. `npm install --legacy-peer-deps` removed it and the 18 packages only it pulled in (atob, btoa, fflate and the optional canvg/html2canvas/dompurify 2.x chain). npm 10.9 (Node 22, the repo's) also dropped the `libc` fields a newer npm had written, so the committed lockfile is the ORIGINAL minus exactly those 19 entries and the root dependency (checked equal to npm's own result apart from `libc`), and `npm ci --legacy-peer-deps` installs from it unchanged (787 packages, 806 before). eslint clean, vitest 313 files / 5385 passed + 2 expected-fail, both builds pass with CI's placeholders in the bundle; the served licence list went from 230 to 211 packages and names no jspdf. `html-to-image` is just as unused and stays (outside this round, `docs/ROBOTER_STUDIO_DEFERRED.md` 7.5).

### 2026-11-09 — the going-private follow-up, and the classroom Jetson retired

**Why.** Step 1 of the release plan: finish what going private still needed, and retire the classroom Jetson Orin Nano (owner decision: no Jetson is in use at any school, no transition notice; its database objects dropped with a rollback; its code deleted). Stacked on `chore/ship-private-readiness` (PR #49), one PR.

**Owner answers recorded during the work (binding):**
- The ~750 source headers keep „Copyright <year> Sven Danil Borodun (EduBotics)"; the placeholders „[Anbieter – wird nach Klärung der Rechtsform ergänzt]", „[Anschrift – wird ergänzt]", „[Kontakt-E-Mail – wird ergänzt]" replace the licensor's name, address and personal e-mail only in the legal documents and installer texts.
- The Inferenz page runs „In der Cloud" only, AND the local-inference UI that only served the Jetson flow is deleted rather than kept as dead code (`ControlPanel`, `InferencePanel`, `PolicyDownloadModal`, the file browser and its modal, `CompactSystemStatus`, `SystemStatus`, `EpisodeStatus`, `FullTaskStatus`, `ProgressBar`, `Tooltip`, `constants/paths.js`, their tests and CSS, the helpers only they used, the eight registry icons and two toast kinds only they drew). Server-side inference (`InferenceManager`, `START_INFERENCE`, `_preflight_contract`) is unchanged.

**Measured, not assumed:**
- The Inferenz page had no local target: its workspace rendered only behind a claimed Jetson, and every shipped robot image (amd64, opi) carries CPU torch, where `load_policy()` refuses.
- The Orange Pi's open_manipulator base (`open-manipulator-jetson-base:4.1.4`) was built ONLY by the Jetson path (`BUILD_BASE_ARM64=1 PLATFORM=arm64`); deleting that path would have left the Pi's base unbuildable. It moved to `BUILD_BASE_OPI_OMX=1 PLATFORM=opi`, name kept.
- CI durations of successful runs on 4-vCPU public runners: docker build amd64 p50 29.6 / p90 45.4 / max 50.4 min (one release build cancelled at 61.4 under the old 60), opi p90 20.2; python-tests p90 18.0; react-tests p90 4.4; trainer image p90 12.8, max 19.2.
- Egress hosts for the Pi IT sheet from anonymous HEADs: release assets redirect to `objects.githubusercontent.com`, GHCR blobs to `pkg-containers.githubusercontent.com`, Docker Hub blobs to `production.cloudfront.docker.com`, Hugging Face to `us.aws.cdn.hf.co` and `cas-server.xethub.hf.co`.
- usbipd-win is GPL-3.0 (its repository's `COPYING.md` at tag v5.3.0), not GPL-2.0 as `THIRD_PARTY_NOTICES.txt` and the EULA said.
- Migrations 000 → 052 replayed on PostgreSQL 16 with stub Supabase roles; 053, its rollback and 053 again cycle cleanly; `053_retire_jetson_assertions.sql` 12 PASS after 053, T1–T4/T6/T7 fail after the rollback as stated; the schema after the rollback equals the one before 053 apart from `inference_runs.jetson_id`'s column position.

**What changed:**
- Going private: artifact retention (installer 14 → 1 day, opi marker 5 → 1, versions-env 90 → 3); timeouts at twice the p90 (docker build 60 → 120, trainer image 60 → 90, python-tests 25 → 45, react-tests 10 → 20); `.github/dependabot.yml` (7-day cooldown, majors only for GitHub Actions, every lockstep pin ignored; the cloud API stack gets patch and security PRs, see the verification round below); the Pi runbook provisions from the release tarball, the IT sheet asks for port 80 inbound only; usbipd-win's licence corrected; the licensor's personal data replaced by placeholders.
- The Jetson: `routes/jetson.py`, `services/jetson_sweep.py` and their probe entries (22 tables / 22 column sets / 45 RPCs); migration 053 and its rollback and assertions; the React slice, client, hooks, logout release, chip, teacher section and pairing modal, target switch, :9091 first frame and `jetsonIncompatible`; the `-jetson` images, `PLATFORM=arm64`, `Dockerfile.arm64` and the Jetson CI steps; `robotis_ai_setup/jetson_agent/` and `docs/JETSON_DEPLOY.md`.
- Kept on purpose: `inference_runs`, its old `backend = 'jetson'` rows and the backend CHECK (the teacher's history still labels them „Klassen-Jetson"); `touch_updated_at()`; the Pi agent's self-repaired files byte-for-byte (a byte change renews them on every fielded Pi); `sendRecordCommand`'s `start_inference` case and the INFERENCE task type (shared wire contract).

**Owner actions left open:** once this release is live, revoke the Hugging Face token that `EDUBOTICS_JETSON_HF_TOKEN` held, then delete the three Railway variables (`EDUBOTICS_JETSON_HF_TOKEN`, `SUPABASE_JWT_ALGORITHM`, `SUPABASE_JWT_SECRET`); if `SUPABASE_JWT_ALGORITHM` was ever `HS256` in production, rotate the Supabase JWT secret (`docs/deploy/DEPLOY.md` §4b). Fill the licence placeholders before the public launch; by owner decision no release gate checks for them.

**Verification round (same day).** An independent verification of the branch found no code defect in the retirement; its findings were licence and privacy hygiene, an unsafe runbook step, stale docs and the Dependabot policy:
- The personal-data check in `tests/test_third_party_notices.py` describes the shape of contact data (`PERSONAL_DATA_PATTERNS`) and proves itself on invented examples, instead of listing the data it guards against.
- The Pi runbook's provisioning block ran `sudo ./pi_agent/setup.sh` after `sha256sum` printed FAILED when pasted as one block (reproduced with a tampered tarball). It now runs in a subshell with `set -euo pipefail` and stops with a German ABBRUCH sentence before anything is unpacked; `tests/test_pi_runbook_provisioning.py` runs the block as pasted with a fake `curl` and `sudo`.
- The Pi IT sheet names the phone-camera receiver on TCP 8444 (off by default, opened by no shipped page) and says the Hugging Face upload hosts were not measured.
- The Dependabot actions PR was red by construction: `test_trainer_image_shape.py` pinned three action SHAs as literals. It now compares the trainer workflow's pins with the other workflows'. Majors stay proposed for GitHub Actions only.
- Owner decision: the internet-facing cloud API stack gets patch-level and security PRs. Its `ignore` entries name only minor updates, because GitHub never applies an `update-types` ignore to security updates (changelog 2021-05-21; dependabot-core's `IgnoreCondition#ignored_versions`), while a bare name blocks them. `test_ci_supply_chain_pins.py::CloudApiPinsFollowRequirements` makes such a PR red until ci.yml installs the new version, and `test_trainer_image_shape.py` and `cloud_training_api/app/tests/test_r2_client.py` read the boto3/botocore pins from `requirements.txt` instead of literals (the latter still asserts that the installed versions are the shipped ones), so moving `requirements.txt` and ci.yml together is enough.
- `ci.yml::base-version-guard` now fences the Orange Pi's open_manipulator base too: a non-comment edit to `open_manipulator/docker/Dockerfile` must move `OMX_BASE_IMAGE` in `build-images.sh` (simulated diffs: no bump fails, a bump passes, a comment-only edit passes, a crossed or cosmetic bump fails). `bump-upstream-digests.sh` lists both bases it reports under "To change a base WE build".

### 2026-11-05 — preparing the private repository and the CI supply chain

**Why.** The owner wants the repository private and EduBotics shipped publicly.

**Measured live that day:**
- `/version` pointed every GUI and Pi at this repository's release assets, which answer 404 anonymously once the repository is private, so every update would have stopped silently.
- The API served `/docs`, `/redoc` and `/openapi.json` (89 paths, 8 admin) to anyone.
- Four jobs ran `npm install -g @railway/cli` (unpinned, postinstall with floating dependencies) while `RAILWAY_TOKEN` sat in the job env.
- `schema-probe` held the real service-role key during an unhashed `pip install`, although an import never opens a connection.
- `supabase/setup-cli version: latest` had moved to the major 3.0.0 hours after the last production apply, which used 2.122.0.
- PyInstaller was unpinned; 6.22.3 built v2.37.0.

**What changed:**
- A release channel (`vars.RELEASES_REPO` + `secrets.RELEASES_REPO_TOKEN`; unset = old behaviour).
- The Railway CLI as one pinned, SHA-256-checked binary step, with the token only on the steps that run `railway`.
- A dummy probe key; Supabase CLI and PyInstaller pins.
- Docs off unless `EDUBOTICS_API_DOCS=1`.
- `tests/test_ci_supply_chain_pins.py` (mutation-checked: six deliberate regressions each fail it) and `app/tests/test_api_docs_off.py`.
- Runbook: `docs/deploy/PRIVATE-REPOSITORY.md`.

**The licence (owner: proprietary EULA; the licensor's legal form is still open, placeholders since 2026-11-09).**
- **Before:** the installer said Apache-2.0 (and still named Docker Desktop). 749 EduBotics files carried an Apache-2.0 header, 74 of them in the robot server package that ships as source in the public images. The rebrand commit `f74ef852` (2026-03-28) had replaced „Copyright 2025 ROBOTIS CO., LTD." with „Copyright 2025 EduBotics" in 46 files derived from ROBOTIS's web app, which Apache-2.0 §4(c) forbids.
- **Licence files:** a German EULA, root `LICENSE`/`NOTICE`, `THIRD_PARTY_NOTICES.txt` with the GPL/LGPL written source offer, and the SPDX 3.29.0 texts of Apache-2.0, GPL-2.0/3.0 and LGPL-2.1/3.0.
- **Headers:**
  - 703 EduBotics headers became proprietary, with the year of each file's first commit, all 2026;
  - the 46 derived files got the ROBOTIS line back, plus a modification line;
  - 48 more ROBOTIS files we changed got the modification line.

  The edit was proven header-only: all 800 diffs touch comment lines within the first 32 lines.
- **Generators:** two licence-list generators (Python GUI, npm build).
- **Installer:** a German wizard (`German.isl`).
- **Manifests:** `package.json`/`package.xml` declare the real licences.
- **Font:** the unused `PretendardVariable.woff2` (no licence file) was removed.

**Bug caught on the way.** The first header pass split files with `str.splitlines()`, which also breaks at `\x85` / ` ` inside string literals. The robot-server suite failed collection on `handlers/output.py`; the pass was reverted and redone splitting on `\n` only.

**Release preflight:** checks the channel before W1 (private repository without channel, missing or expired token, non-public channel).

**The verifier's round (one independent agent, MERGE AFTER FIXES).**
- **Modification lines:** 31 of the 48 were on ROBOTIS files byte-identical to upstream. `git log --follow` had mis-followed tiny identical `__init__.py` files and missed the absorb commit. They were removed, as were 3 on restored files whose only change had been the rebrand. Every one of the 34 is byte-identical to `b0b601fa` again.
- **`StudentApp.js`:** split out of `App.js` on 2026-04-16, it had been made proprietary. It now carries the ROBOTIS header.
- **Shortened ROBOTIS headers:** nine had lost Apache sentences or `Author:` lines. Each got its full upstream header back, keeping EduBotics' own notes below it.
- **Preflight:** it now proves the token can WRITE, by creating and deleting a draft release; checked once against the real API.
- **Web licence list:** includes tailwindcss, vite and rolldown, whose code ends up in the bundle.
- **Pi tarball:** carries `LICENSE.txt` and `THIRD_PARTY_NOTICES.txt`; the step was run whole under bash in a copy.
- **Installer:** gets `AppCopyright`.
- **Download repository:** rulesets, Actions off; v2.36.0 mirrored for rollback.

**Still open:** the owner's channel move, plan choice and flip; the EULA's legal review; hash-locked installer requirements and signing; the rootfs's missing `copyright` files (`docs/KNOWN-ISSUES.md`); the rest of the 2026-10-25 security review.

### v2.37.0, 2026-11-01 (build) — the training-hour ledger (migration 052)

**Why.** At v2.36.0 a training credit was not a record: `start_training_safe` / `get_remaining_credits` counted
`trainings WHERE status NOT IN ('failed','canceled')`, so every path that ended a row `failed` or `canceled` was a
refund, whoever caused it and however much GPU time had run (verified in code). Seven
holes: „Abbrechen" after 3 h 29 min gave the credit back while the public 10 000-step mirror kept usable weights (H1); „Konto löschen" was the same as a mass cancel (H2); every failure refunded, self-caused ones
after GPU time included (H3); the policy choice was an environment setting, so a student calling the API directly
could start a 10 h VLA on an A100 for one credit unless Railway set `ALLOWED_POLICIES=act` (H4); deleting a student
or an empty workgroup gave its CONSUMED credits back to the teacher's pool, so delete + recreate was unlimited credit —
the recycling hole (H5); the pool could be spent twice because any role could start (H6); and the start and the quota
counted different rows after a group change (H7). The spec (a gitignored throwaway, deleted after the release) was
written by one architect and reviewed three times by fresh reviewers (review 1: B1, M1–M5; review 2: M1, a host faking a model's
SHA-256 to bill the student an S7; review 3: minors only), every fold decided by the owner.

**Owner decisions** (the spec's decision list and the design's answer rounds). The unit: 1 hour = 1 started hour of counted GPU training
time; a start reserves min(3, free, member hours left), the training's limit is its reserved hours, the charge at the
end is ceil(counted seconds / 3600), 0 possible, the rest released (rounds 1–2: 1B, 13A, 14A, 15A; D10); a reset at
the release (11C: every balance 0, the admin re-grants, teachers hand out anew); never expiring (10A); students only,
ACT only, enforced by role in the API AND the database (T2A, H4/H6); the teacher and the student may stop a running
training (T5A); the Modal training app is stopped (T1B). D1 lost GPU time counts against the limit, never the hours
(`lost_seconds`), refined by N2 B (lost time ends at the last real training evidence); D2 training time starts at the
first running write; D3, replaced for S19/S7 by Q-C; D4 admin compensation (`POST /admin/credit-grants`, mandatory
reason, outside the teacher pool); D5 one per-member limit per group, never reset; D6 a stopped training is
continuable like a capped one; D7 `/me/delete` cancels without publishing and charges the started hours; D8 deleting a
teacher with free hours revokes them; D9 no banner, the release outside lesson time; D11 no gate on
`deletion_requested_at`. N1 A compensated hours are fungible; N3 A the S4/S37 split. Q-A B S4 and S18 publish a ready
checkpoint like a cap (`attempts_out` / `no_gpu`); Q-B C lost attempts stay free and become visible; Q-C B a host's
S19/S7 needs two distinct hosts; Q-D A a compensation naming a training restores the member's limit headroom; Q-E the
Modal rung stays in the code and OFF. OQ-1 A R2 enforces the manifest's signed SHA-256 at upload, behind proof gate G0
(G0 B: implementer B runs it on the TEST bucket); OQ-2 C a confirmed S19 charges 0; OQ-3 B `ckpt-bad` refuses only on
proof. R3-1 B a confirmed S7 publishes the newest checkpoint that passed (`content_refused`); R3-2 B an intact
`train_config` complaint needs two distinct hosts (`config_complaints`); R3-3 B a checkpoint is due every two
intervals (`checkpoint_overdue`). OQ-R4 A by default: no time-based checkpoint rule (R18). OQ-B1 (after the build):
a ready final beats a confirmed S7 and is published as the training — keep.

**What it cost.** Gate G0 failed on its first live run (2026-10-29, `edubotics-training-test`, created that day: no
test bucket had existed): R2 answers 400 InvalidRequest „You can only specify one non-default checksum at a time." to a
PUT that carries `Content-MD5` AND `x-amz-checksum-sha256`, the honest one included. The owner allowed dropping
`Content-MD5` (Q1 A); gate G0b probed eight variants in one live run: V1 (the SHA-256 signed, no `Content-MD5`, no
algorithm header) passes — a wrong body 400 BadDigest and not stored, a missing or forged header 403, HEAD with
`ChecksumMode=ENABLED` returns the signed SHA-256 — as do V2 and V4b; a query-string checksum is ignored (a wrong body
is stored) and an unsigned checksum header is a signature mismatch; a plain upload carries only R2's CRC64NVME and a
CopyObject copy no SHA-256 at all (a kept copy is therefore stream-hashed when judged). G0 on the shipped `presign_put`
then passed (live run 2 of the 6 allowed). The worker sends the API's headers verbatim, so no trainer image, handler
hash or Modal deploy was needed. Implementer B ran out of its weekly usage in the middle of the tests and resumed three
days later.

**Measured** (the build, 2026-11-01). 052's self-check passes inside the migration; its hand-run assertions passed
265 PASS at the build, 292 PASS after the fix round (T42 the waiver proof, T43 the stall clock) and 326 PASS
after fix round 2 (T44 the checkpoint-ready lock incl. two-connection races in both orders, T45/T46; the
header of `supabase/tests/052_credit_ledger_assertions.sql` carries the count), 104/104 PostgREST checks, nine races without a deadlock, the
rollback refuses while a `ledger` row is active and restores 051's 73 functions with their ACLs. The schema probe is
23 tables, 23 column sets, 55 RPCs at the build, 56 after fix round 2 (passes on 052, fails on 051), and a v2.36.0 API boots against 052. Suites on the
integration head before the fix round: cloud API 1183 (also on python:3.11-slim), setup 2716 (5 errors =
`test_gui_theme` without `_tkinter`), pi 594, jetson 30, modal_inference 117, vitest 319 files / 5467 (+2 expected
fail), eslint 0, both vite builds. After the fix round: cloud API 1195; after fix round 2: 1215.

**Verification and its fixes** (two fresh zero-trust verifiers on their own local
Supabase stacks; the owner decided every finding). V1-M1 (major): `_finish` judged a fresh start by
`resume_from_step` alone, which only `/start` writes, so two distinct hosts that skipped `/start` got the S19 waiver
and the WHOLE training was charged 0, an earlier attempt's honestly trained hours included — fixed in the API AND
the database: the waiver needs `resume_from_step` 0, a `running` attempt, no continuation, `train_seconds_used` 0 and
no ready checkpoint (`training_worker._waiver_blockers`; `finish_training` raises P0073 otherwise, which the API logs
at ERROR and answers with a requeue); anything else is requeued like a lost attempt
(`host_unfit:lerobot_error_not_fresh`). V1-m1: 049's `update_training_progress` reset `step_advanced_at` on every
running write, so heartbeats alone held an idle attempt to the limit — 052 now resets it only when NULL, on the first
queued → running write or on a rising step (R18 restated); a step-only write may still LOWER the step, so a host
sending 0, 1, 0, 1, … restarts the clock on every rise (found by implementer A; the owner chose to document it,
not to close it). V1-m2: four surviving mutants (M19 a group history
without its ownership assert, M17 a literal `p_max_hours=3`, M20 foreign reason texts in `/me/export`, M6 an intact
content complaint counted as `train_config`) each got a test that kills it. V2-M1: this entry. V2-m1: the old
v2.36.0 admin dashboard's PATCH still writes the dead `users.training_credits` after W1, and the old teacher web gets
405 between W2 and W3 — DEPLOY says: no teacher or admin dashboard from W1 until W3 has finished. Not changed by
decision: V1-m3 (an operator's raw classroom handover keeps the old teacher's account; no API route does it), V1-o1
(lost time shortens the training while ceil still bills the started hour, D1), V2-m2 (052 is not re-runnable after its
rollback, documented), V2-m3 (a fake fixture on another branch).

**Fix round 2** (the fix round's own fresh verifiers, owner decisions 2026-11-01). V3-M1: `_ckpt_done` authorised
once, verified the R2 objects (seconds to minutes) and then wrote `state = 'ready'` filtering only the checkpoint
row, so a ckpt-done held back until its attempt had been requeued — or until the training was failed with the S19
waiver — still made the checkpoint ready afterwards, beating E50 and the waiver's „no ready checkpoint". 052 gains
`mark_checkpoint_ready` (the one writer of a ready checkpoint, under the trainings row lock: only while the row is
running, the attempt current and running and the checkpoint uploading); on false the API runs nothing after it and
answers 409 `not_uploading`, which the worker answers with „skipped"; the boot probe calls it with training 0 (56
RPCs). `claim_checkpoint_mirror` and `hf_publish.mirror_sync` refuse a row that is not queued, running or succeeded.
The waiver gains a sixth condition, `current_step` 0 (an honest worker sends `lerobot_error` only when it logged no
new step), in `_waiver_blockers` and in P0073. The two S19 marks that cannot lead to the waiver
(`host_unfit:lerobot_error_not_fresh`, `host_unfit:lerobot_error_waiver_refused`) became dataset-class, so two of
them end in S4. Every waiver condition got a test of its own (removing the `no_start` blocker had kept the suite
green, and `resumed` is unreachable from `_finish`, kept as defence in depth), and every new guard was proven by a
mutant that makes a test fail. The docs were corrected where they had said too much: a confirmed S19 never waives
an earlier attempt's charge, R2's pair can waive at most the confirming attempt's own time, and idle heartbeats had
defeated only the stall rule — `_checkpoint_overdue` never reads `step_advanced_at`.

**Fix round 3** (the final end-to-end verification, 2026-11-01). A fresh zero-trust verifier re-ran the feature on
its own local stack (a 051 world upgraded to 052, two API instances against MinIO standing in for R2, the races, the
rollback) and found no defect in behaviour: ready. Of its deliberate mutants of 052 and the API, 13 survived the 326
labels and the 1215 API tests; S1 (a start cap of 4, bounded by the CHECKs) and Q1 (the settlement's heartbeat gate,
while counted seconds imply a heartbeat) are equivalent and stay. Each of the other eleven now fails a test that
passes without it, proven by running it: T47–T53 of the 052 assertions (W3/W4 the waiver's continuation and
counted-seconds conditions on their own, K3/K2 `mark_checkpoint_ready`'s attempt-state and current-attempt checks,
B2/B3 the CHECKs `reserved >= 0` / `spent >= 0` — T13b had only ever met the ledger's own shape CHECK —, Q7
`stop_training` publishing only a ledger row, R9 `credit_assign`'s P0066 for another teacher's or a closed account;
349 PASS), `test_stop_preview_rule.py` (one table of ten stop states read by the preview AND by the fake's
`stop_training`: AP2, AP3) and `test_s19_waiver.py` (AW8: only P0073 becomes the requeue, any other `finish_training`
error answers 503). The docs had said too much twice: `POLICY_MAX_TIMEOUT_HOURS` still holds eight entries, of which
only `act`'s is read, and the after-052 counts in the 048, 049 and 050 assertion headers came from a whole-output grep
that also counted psql's echo lines (048 9 ERROR, not 10; 049 1 FAIL, not 25; 050 0 PASS / 0 FAIL, not 1 / 1); every
header now says how it was counted. Suites at the round's head: cloud API 1221, setup 2727 (5 errors =
`test_gui_theme` without `_tkinter`).

**Open.** No real managed start, RunPod placement or W1 against production has run under the ledger; the residuals
R1–R19 are in `docs/KNOWN-ISSUES.md` („Training-hour ledger (052, v2.37.0)").

### v2.36.0, 2026-10-26 — Roboter Studio review fixes

**Why.** A review of v2.34.0 (`main` 593d7e71) RAN the shipped code — the arm64 images `physical-ai-server-opi:2.34.0`
and `code-runner-opi:2.34.0`, real headless Blockly, `test/rig_emulation.py::Rig`, CPython 3.12 and javac 21 — and
found six major defects (M1–M6), nine Blockly built-in deviations (B1–B9), nine code-suite defects (C1–C9) and three
editor/preview gaps (E1–E3), none of them in `docs/KNOWN-ISSUES.md`; M1–M6 were reproduced a second time by the
conductor. The spec (`docs/plans/2026-10-25-studio-review-fixes/spec.md`, gitignored) was re-derived from the code by
an architect and reviewed four times (review-1: MA-1…MA-5; review-2: MJ-1, MJ-2; review-3: MJ-A, MJ-B, MJ-C; review-4:
MAJ-1), each fold accepted by the owner, and rebased onto `main` 47aea6fa when the V1 (v2.35.0) merged first (OQ-6):
every edu id became `v1_studio` or a registry lookup, every finding was re-verified there. Three implementers worked
on disjoint files (A: the Blockly interpreter and handlers; B: the code path, `robot_api.py`, the runner; C: the editor,
the preview, these docs); the conductor pre-committed the one pin B9 broke in a file A owns
(`test_rs_impl_b.py::test_melde_strips_newlines_so_a_fehler_line_cannot_be_forged` now asserts „no newline, does not
start with `[`", true before and after B9), so both branched from it.

**Owner decisions.** OQ-1 A (M6: „bewege zu"/„aufnehmen" refuse „Position von"; „ablegen bei" keeps it; the text API is
unchanged, only its docs); OQ-2 A (M2: a 500-line burst, then 20 lines/s at the runner — after the burst the student
sees the server's `ausgabe` refill of about 5 lines/s, accepted in Verify-1 below) with OQ-2b (stderr the same); OQ-3 A (B1:
an empty socket of „vergleiche", „und“/„oder“, „nicht“, „Rest von“ is refused in German, INTENTIONAL #9); OQ-4 A (M1:
lexical scope — own parameters, else globals); OQ-5 B (B9: ASCII brackets, a leading `[` guarded by an invisible
U+2060); OQ-6 V1 first. Review-1's MA-1…MA-5 and every minor, review-2's, review-3's and review-4's findings were
accepted as written.

**Measured.**
- M1, the race: `probes/verify/f1b.py` (a hat and the main stack both calling `fahre(ziel)`) logged `Ablage, MAIN-ENDE`,
  then the hat's own call failed „„Wenn Ereignis empfangen": Block hat kein Ziel erhalten." — main's restore had popped
  its binding — and the arm never reached „Start". The forced three-Event test read `{'A': ['Start', 'Ablage'],
  'B': ['Ablage', None]}` on main (`{'A': ['Start', 'Start'], 'B': ['Ablage', 'Ablage']}` after); concurrent recursion
  sum(6)/sum(10) gave 26 and 50 on main, 21 and 55 after; a Barrier form passed 20/20 on main and is not used.
- M4, the step: program `x = 0 / robot.home() / x = 1 / …`, breakpoint L2: on main step 1 → L3, step 2 → nothing for
  2 s, step 3 → L4 (the line's robot call met the re-armed pause); after the fix L2 → L3 → L4 → L5, one press each.
  With a worker thread making robot calls the stock debugger was stuck after one step in 0 of 8 runs reaching the next
  line, 8 of 8 after.
- M5, the last values: stale in 2/6 (architect) and 6/8 (review-1) runs on main. In the rebuilt arm64 image, three
  programs with a worker looping robot calls while `main.py` ends (`count`, `wait`, `log` loops), 24 runs each: the
  stock runner ended on the last value 5/24, 20/24, 14/24, the fixed one 24/24 in all three; the time from the
  program's last statement to the end 0.44–2.73 s stock, 0.38–1.02 s fixed; whole-run medians 2.86 / 2.8 / about
  1.9 s fixed (the old „0.4–1.4 s" figure is replaced in `CLAUDE.md` and `docs/KNOWN-ISSUES.md`). The longer runs were
  first blamed on the program BODY and the unfair `_Rpc._lock`; fix round 1's verifier re-measured a `count` loop,
  16 runs per runner: body median 2.03 s stock and fixed, end 0.83 s (0.33–0.85) after the last statement fixed
  against 0.32 s stock (which ended on the last value in 7 of 16) — the extra ~0.4–0.5 s is `LiveValues.final`
  waiting out the server's `VARS_MIN_INTERVAL_S` floor at the END. The unfair lock stays (pre-existing).
- M6 (simulator, cube at (0.17, −0.03), yaw 0.6; `omx_full` and `v1_studio` alike): „aufnehmen (Position von)" put
  the lowest fingertip at 27.0 mm with the roll joint at ±1.571 rad; the composite „Greife" at 15.0 mm with
  +0.807 / −0.796 rad; „bewege zu (Position von)" at 15.0 mm with an open gripper at the cube's mid-height.
- B1–B6, the built-ins: the review's 232 real-Blockly programs through `test_blockly_conformance`'s own runners
  (`architect-probes/blockly/compare_builtins.py`): 44 disagreements on main, 39 after — every remaining one an
  INTENTIONAL entry (#2, #7, #9, #10) or the corpus' `umlaut_var` harness artefact.
- B6, the recursion depth, each recursion in a FRESH thread under pytest: statement-call recursion 140 levels,
  value-call recursion 98, the corpus' `tief` shape (`1 + tief(a − 1)`, the call inside a math socket) 163 — on main
  and on the frame-free design alike; a socket helper with one extra frame drops `tief` to 140 and leaves the other two
  unchanged, so only the `tief` pin (≥ 155) catches a helper frame (in pytest's main thread the numbers are 136 / 95).
  The pins: ≥ 135 / ≥ 95 / ≥ 155; depth 2000 reads `_TOO_DEEP_DE`. A depth cap of 60 was rejected (it refused the
  corpus' `proc_depth_100`, which main runs).
- B7: one „hebe an" over a table Ziel rose 0.15 → 0.204 m on the OMX and 0.11 → 0.136 m on the V1, then published
  nothing; the no-op warning ended „„Greife" hebt das Objekt bereits vom Tisch ab." in every program.
- B8: the composite „Greife" out of reach and `move_to` an unreachable Ziel said „markierten Greifbereich" / „bitte
  das Objekt …" on both profiles, rig and simulator.
- C2: `robot.wait(10**400)` raised `OverflowError` in `math.isfinite` on the reader thread and dropped the
  connection; C5-b: CPython 3.12's C encoder gives up between 5 000 and 10 000 nesting levels.

**Saved-program and visible behaviour changes** (each a deliberate change, by name):
- **M1 / OQ-4:** a „Funktion" that read a parameter of its CALLER now reads the global — a saved program can drive
  elsewhere or stop with „Block hat kein Ziel erhalten."; concurrent calls of one function no longer read each other's
  arguments, and a global of a parameter's name is no longer overwritten during a call.
- **OQ-3 (B1):** an empty socket of „vergleiche" (every operator), „und“/„oder“, „nicht“ or „Rest von“ stops the
  program with a German sentence; „beschränke" with an EMPTY upper socket has no upper bound (`inf`, as the preview;
  it was 0 — the corpus case `constrain_empty_high` read 1 on the robot and 50 in the preview).
- **B2:** an empty VALUE (a variable never set) in any number socket, „wiederhole" included, stops the program with
  „Hier wird eine Zahl gebraucht — der Wert ist leer (hat die Variable schon einen Wert bekommen?)."; „ändere um 1" on a
  variable holding wahr gives 2 (wahr counts as 1; it gave 1).
- **B3:** element 0 in „füge ein … von hinten" and „nimm Teilliste" (either end) stops the program.
- **B4:** a text in „hole Element" (GET) and „nimm Teilliste" now RUNS — it answers a character / a sub-text — where it
  stopped or answered `[]`; „nimm Teilliste" of anything else that is not a list (a tuple included) stops the program.
- **B5:** a fractional count in „erzeuge Liste mit … Mal" and fractional or infinite bounds of „Zufallszahl" stop the
  program (they were truncated).
- **B6:** a too-deep recursion reads „Das Programm ist zu tief verschachtelt — eine Funktion ruft sich zu oft selbst
  auf, oder Blöcke stecken zu tief ineinander." instead of „Der Block „Funktionsaufruf" konnte nicht ausgewertet
  werden.".
- **C1:** a timeout of 0 in „warte bis … sichtbar" / „warte bis Greifer hält" (and `wait_until_seen` /
  `wait_until_held`) looks once instead of never, and a positive timeout takes its last look AT the deadline (a
  condition that turns true in the last 0.2 s is seen).
- **C5:** a Java program passing a `char` or a `CharSequence` (e.g. a `StringBuilder`) to `Robot.speak` /
  `Robot.toast` now RUNS where it stopped with the generic type sentence; NaN/±Infinity reach the server and are
  refused in German with the Java names.
- **C9-a:** None inside a list or as a dict value reads „nichts" (also inside „erstelle Text aus").
- **C2:** `robot.speak(10**400)` / `robot.toast(10**400)` now RUN (they ended „… abgebrochen (Code 1)." with no
  line), and `robot.wait` / `robot.tone` with such a number get the parameter's range sentence.
- **E1 (at run time):** a recording called through a function alias (`from robot import replay as abspielen`,
  then `abspielen("A")`) is now sent with the run, so the program runs; before, no scan found the name and the robot
  refused the call (`trajectory._unknown_recording_de`).
- **M2:** a text program's `print` burst shows up to 500 lines at once, then the server's `ausgabe` refill of about
  5 lines/s (the runner forwards at most 20/s after its burst; it forwarded 20/s from the first line), stdout and
  stderr alike.
- **M6:** „bewege zu" and „aufnehmen" with „Position von" stop the program with `_POSITION_VON_IN_DESTINATION_DE`.
- **B9:** „melde", `print` and `robot.log` lines keep their square brackets (no more parentheses); a line starting with
  `[` gets an invisible U+2060 in front — visible change, no stop.
- **B7, B8, C3, C4, C5-b, C6, C8, M3 (wording only):** „hebe an" keeps its Greife clause only while an object is
  carried; an unreachable Ziel or point names itself, and every Greifbereich sentence reads „Sim-Tisch" in the
  simulator; a toast level names its four choices; a Greifziel as the target of `robot.move_to` / `pickup` /
  `drop_at` reads `GREIFZIEL_AS_TARGET_DE` and an argument the encoder cannot write `NOT_SENDABLE_DE` (both were the
  generic type sentence); a `package` line in `Main.java` reads `no_main_class`; the band top of
  `greifer_schliessen_rad` is refused with „muss mindestens … und kleiner als … sein"; a from-import typo names the
  method or the module.
- For the record (not a stop): during a „Schritt" every thread of a Python program runs (M4), and `sys.exit("text")`
  now prints its text (C9-b).

**How the merged code differs from the spec** (documented as the code is): C2's once-per-run traceback is a counter,
`RunSession._internal_errors`, not a flag; C5-b's 2 000-deep list REACHES the server and is refused with the
parameter's own sentence — only a list beyond the encoder's 5 000–10 000 levels is `NOT_SENDABLE_DE`; the launcher's
student-value checks are `type(x) is str`; the `robot.wait(10**400)` smoke is two rows (`py_wait_huge_int`,
`py_wait_huge_int_then_log`); `object_position`'s `doc_de_block` closes „ablegen bei“ with U+201C; E1's Python call
regexes take a Unicode call name (so a non-ASCII function alias is found), its replay lint skips a `def replay(` /
`class replay(` head, and `CodeEditor.jsx::assetCompletionSource` passes the whole document to `assetArgContext`
(a file outside the spec's list, owner-accepted under review-1 MA-5); E2's comment closes its quote with U+201C like
the preview's other comments; the preview reserves `threading` and `_durchgang`. Found by implementer A and left as a
residual: an unreachable table Ziel in „bewege zu" still logs `table_ziel_hover`'s „Anfahrhöhe … reduziert" warning
before the new refusal.

**Rejected, for the record.** M1: a lock held for the whole call (serialises hats with main), copy-on-call of the
whole dict (globals written in a function would be lost), a dynamic-scope chain (OQ-4 B). M3: a new exit-dict key
(`module`; it failed two lockstep tests) and `import_cycle`. M4: skipping the gate for main-thread calls (the server
cannot tell threads) and a „step done" frame. M5: a retry after `skipped` (unreachable with the after-stamp). E2:
rendering the observation pose as `robot.home()` (an operator setting) and the skip as a `try/except` (a text program
cannot tell a skip from a real refusal). B6: a depth cap and `sys.setrecursionlimit` (process-wide in the ROS node).

**Fix round 1 (Verify-1, 2026-10-26).** Two fresh verifiers (A adversarial correctness, B regression and delivery)
passed the round with no blocker; the owner decided every finding (`owner-decisions.md` row „Verify-1"): the print rate
(5 lines/s after the burst) and E3's order difference are accepted and documented, the rest fixed by one implementer:
- **R1:** `test_blockly_conformance.py::test_every_intentional_refusal_is_the_robots_german_sentence` pins every
  INTENTIONAL case whose robot side is a refusal (#2, #3, #8, #9, #10) to its exact German sentence; reverting the B1
  „vergleiche" refusal, the B3 setIndex refusal or the B3 sublist refusal left the suite green before (verifier A's
  three surviving mutants) and fails it now.
- **R2:** the not-a-literal replay warning flagged a student's own `def replay(…)` / an unimported bare `replay(x)`
  (E1 had made every bare `replay` the robot's). A bare `replay` is now the robot's only where the file binds it from
  robot (`from robot import replay`, a multi-line list, `*`, an alias) — for the lint and for the exact scanner's
  usage, rename, hover, completion and missing-recording warning alike, so such a call is also no longer a use, a
  rename target or a reason for „Bitte zuerst den Workflow speichern"; `collectCodeReplayNames`' loose half is
  unchanged (it still fetches such a name; a 404 drops it).
- **R3:** an exception subclass whose `name`, `name_from` or `obj` raises (a property, `__getattribute__`,
  `__getattr__`) made `classify_exception` raise, and the run read „… abgebrochen (Code 1)." with no line and no
  `[TECHNIK]` (for `name`/`obj` already in v2.34.0); the three are now read through the base class's member
  descriptors (all 15 hostile shapes raised before, none after), and a failing `traceback.print_exc()` is guarded.
- **R4:** an exception message holding a line break put a raw newline into the `[TECHNIK]` line (a second,
  sentinel-looking Protokoll line); every line break there is now one space, at the server, so an old runner is
  covered too (pre-existing).
- **R5:** these docs — the mixed-image-tag entry completed, the print rate and the M5 timing stated as measured.

**Open.** Nothing here has driven a real arm; the residuals are in `docs/KNOWN-ISSUES.md` („Roboter Studio review
fixes").

### v2.35.0, 2026-10-25 — the V1 replaces `edu6_studio` and `edu1_studio`

**Why.** The owner replaced both EduBotics Feetech arms with one new 5-DOF arm, the V1 (Roboter Studio only,
follower-only). The V1 has the Edu:1 topology (joint1 yaw, three parallel pitch joints, a roll, a rotating two-blade
claw, six servos with STS3250 on joints 2/3), so the route chosen was „edu1 → V1": the Edu:1 pipeline rewritten
with V1 constants rather than a new arm family. Deltas against the Edu:1 export, measured on the CAD: joint1
z 0.0442 (0.0492), joint2 z 0.04175 (0.04075), joint5 0.07195 (0.06095), the fingertip 108.6 mm past
`end_effector` (86.25), joint4 ±1.92 (±2.0071), a new base (`Base_part.2.step`); L2, L3, ALPHA0 and the
G-offset identical. `edu1_ik.py` with eight literal edits reproduced an independent URDF parser to 0.0 over
3000 poses (FK∘IK residual ≤ 2.39e-6 m). Build spec `docs/plans/2026-10-25-v1-arm/10-spec.md` (rev3).

**Owner decisions.** D1 both edu profiles removed; D2 profile `v1_studio`, asset `v1`, „V1 – Roboter Studio";
D3 joint4 ±110° (`1.9198`, inward; link4 passes link3 at 4.2 mm at +110°); D4 migration 051 keeps the edu ids for
stored rows, the API refuses them on new uploads (a clone copies stored rows verbatim), `edu6_arm_records` kept; D5 a stored edu id falls back to
`omx_full`; Q1 the adapter PCB left out of the 3D view; Q2 the j2/j3 encoder windows as on the Edu:1; Q3 the board
origin stays 0.18 / 0.075 with an own printed V1 mat; Q4 no-go coverage as on the Edu:1 (gap VG1); Q5 claw open
0.90; R1 the inner ring drawn at 0.10 with no server guard (gap VG5); b1 the goal-edge ceiling 130 for the V1
(246 was an edu6 number and latently wrong for the Edu:1 too). Architect decisions: A1 the base frame re-origined
to the table (joint1 z → 0.0502, base mesh +6 mm), because z = 0 is the table in every consumer and the CAD's
base bottom sat at −0.006; A4 the claw gear ratio in the URDF (`LF_joint` mimic −18/19, the 18T/19T spur gears)
and a tip-rise table that is the minimum over both ratios.

**How it was built.** WP-1 (server, cloud, assets, mat) first: `v1_ik.py`, the profile, `V1_LINK_BOXES`, the
catalog (close 0.05), `_POSITION_JOINT_PROFILES`, migration 051 + rollback, the generated and checksummed
`public/v1-urdf/` (`tools/build_v1_urdf_assets.py`), `tools/generate_v1_mat.py`. Then WP-2 (arm container, GUI,
Pi, CI, provisioning: `feetech_arm_node.py`, `feetech_geometry.py`, `EDUBOTICS_FEETECH_*`, `/v1/*` services,
`tools/feetech_provision.py --arm v1`, the generic stale-image token rule) and WP-3 (React, pictures, docs) in
parallel. WP-3: `UrdfTwin`'s `v1` row (yaw π), the re-rendered sprite, light sprite and a four-cell glyph sheet
(the OMX pictures re-render byte-identical), the legacy-label rule in the Sammlung („Früherer EduBotics-Arm",
`LEGACY_ROBOT_TYPES`), the destination store keeping both legacy tags (V1 and Edu:1 share joint names, so a dropped
tag would ghost an Edu:1 Position on a V1), and every comment and doc that named an edu arm.

**Tests restructured, not weakened (React).** Every profile table lost its two edu rows and gained a `v1_studio`
row; the edu6 6-joint fixtures that covered generic code paths (the millimetre jog row, 8-wide recordings, the
reach-annulus resolver) became SYNTHETIC 6-joint fixtures; UrdfTwin's edu6 and edu1 blocks merged into one V1
block (yaw π, world-frame end effector, RL_joint as the claw channel); the cross-profile replay tests now use
v1↔omx (same width) plus every legacy tag on a V1 rig. Deleted outright: none; folded: the edu1 „asset + yaw" test
into the V1 one and „untagged recording on an edu6 rig" into „untagged on a V1 rig". New: the legacy label in the
drawer, legacy tags kept + no ghost on a V1, a lockstep of `ZIEL_TOUCH_TCP_Z_M.v1` with
`V1IKSolver.tool_tip_below_ee_m`, the V1 gripper band 0.5 / 0.70.

**Open.** Nothing is hardware-validated: rig gates VR1–VR16 replace R1–R10 and E1–E9 (`docs/KNOWN-ISSUES.md`,
bench checklist `docs/v1-hardware-bringup.md`). Documented, not fixed: joint jogging has no table check; a real
program starts without a touch-off in this boot (only the app's hidden Start gates it); `home_planner`'s via search
varies index 4, which is the V1's roll; `tool_tip_rise_m` caps its credit at 60 mm against a 66.1 mm table.

### v2.34.0, 2026-10-25 — Roboter Studio semantics: every block and method does what it says

**Why.** An audit ran every Blockly block and every Python/Java robot method against what its preview, tooltip,
docstring and refusal sentences promise, on both `omx_full` and `edu1_studio`, and found the gaps F1–F23 and
N1–N14: count-down loops that ran zero times, every Java fault reading „Zeile 0 in : … (Code 1)", Positions that
lost their pose (Edu:1: 30 of 30 refused), „bewege zu" pressing a held cube about 15 mm into the table, a
simulator that grasped from any height and reached further than the rig, an open gripper reading „hält", and a
hat that never fired again for a cube put back during its body. The owner decided Q1–Q14 (spec
`docs/plans/2026-10-18-studio-semantics/10-spec.md`, revision 9, after seven fresh reviews).

**How it was built.** Three agents on their own worktrees, files not overlapping: Agent 1 the Blockly side and
the editor (the interpreter following Blockly's own generator, measured over 213 programs: 53 disagreements
before, 12 after, every one INTENTIONAL; the row-driven preview, tooltips and ranges from `robot_api.json`, the
sim reach sector), Agent 2 the text API, the runner and these docs (the `doc_de_block`/`arg_key` contract first,
then the Java `Launcher` twin of `student_main.py`, the language-aware refusals, `RunSession.over`, the Q7
two-container smoke), Agent 3 motion and simulator truth (Positions in joint space through a three-rung floor
ladder, the table-Ziel hover, the Q8 grasp wait, the N14 claim-event counter, the fingertip table).

**Measured.** The fault matrix (35 cases) and every Methoden example (70 runs) in a rebuilt runner image against
the branch's server: all per spec; the same smoke against the pre-branch runner fails 26 matrix cases. A
maximal `robot.log` frame costs about 1.8 ms (a maximal `zeige` ~2 ms, the Rule §2 ceiling). The Q8 put-back
rows: 3 grasps for one cube put back twice (1 before). Positions on the floor ladder: grasp-like 0 % refused,
arbitrary near-table OMX poses 26–38 %.

**Fix round, 2026-10-19 (owner decisions on three verifier findings).** (1) A Position taught BELOW the table was
driven to: the reversed rung of `_pose_route` let the target set its own floor allowance (OMX EE z −0.031 with a
link at −0.067 and Edu:1 EE z −0.032 both „finished", saying only „über einen Zwischenpunkt"; the same point as a
Ziel refuses). `motion._refuse_position_below_table` now judges the taught pose's own clearance first, against this
rig's table (the touch-off plane minus `tool_tip_below_ee_m`, else z = 0): both cases refuse with „Die Position „P"
liegt unter der Tischebene — bitte die Position an diesem Roboter neu vormachen." and nothing moves; the probe's
0/−1/−3 mm fingertip cases still run. This first version used the ladder's own models (the box model on the Edu:1,
the point model on the OMX, 20 mm allowance), and its cost was quoted wrongly: „11 of 400 random clear poses
(2.8 %)" counted a population dominated by poses whose lowest point is the fixed link1 at 43.7 mm. The next verifier
measured the poses that matter, tilted Positions that touch the table, and the box model refused 11–86 % of them per
tilt band from 10° to 90° (see fix round 2). (2) One reversed leg was labelled `'via'`; both rungs now label by leg
count. (3) Q14: the wait judged the frame's age, then its look read the age again and raised the camera sentence
when it had crossed 1.0 s in between (5 of 24 seeds with a 30 ms frame fetch on this host; the verifier measured 1
in 24); the wait's look now uses the frame `_wait_frame_usable` judged and returns — 24 of 24 wait until Stopp —
while the look right before the motion stays strict.

**Fix round 2, 2026-10-19 (owner decisions on the next verifier's finding).** The box model reads a tilted Edu:1
claw far below its meshes: of the poses the mesh oracle of `test_arm_geometry_edu1.py` proves clear of the table for
every claw opening with their lowest point 0–5 mm up, it refused 0/229 at 0–10° claw tilt, 30/265 at 10–20°, 155/238
at 20–30°, 220/273 at 30–45°, 120/139 at 45–60° and 111/170 at 60–90°, and all twelve sampled tilted touching
Positions (0.6–19.9 mm up) in the simulator; the OMX's 20 mm allowance drove to a fingertip 19 mm under the table.
`home_planner.pose_floor_clearance` is now the point model on both arms: the joint points (`ik.link_points` at one
sample per link) and the fingertip at the CARRIED claw opening, the solver's closed fingertip set back along the
world approach axis by `motion.tool_tip_rise_m` (an open Edu:1 claw's tips ride up 17 mm at 0.9 rad); the margin is
a Ziel's 1 cm (`motion.WORKSPACE_FLOOR_MARGIN_M`), `FLOOR_TOL_M <= 0` stays the rollback. Measured with the same
oracle and seeds: 0 refusals in every one of those bands, at the closed claw and at each of nine openings, and 0 in
every cell of the verifier's height × tilt table (before: up to 945/1261); the twelve Positions are reached; the OMX
refuses from 11 mm under the table. The price, stated: what the points do not see. Over 10⁶ uniform Edu:1 poses at
random openings, a passing pose can put a mesh up to 83.3 mm below the table (box model: 19.3 mm), worst 16 mm at
0–10° tilt rising to 80 mm at 60–90°, and in the commanded claw band the deepest parts are the claw housing (77 mm),
the blades (64 mm) and link4 (44 mm), not only the blade edges; on the OMX a scratch oracle from the twin URDF puts
the gripper housing up to 75 mm under (86 mm before). A claw opened by hand past 1.0 rad was, until fix round 3, credited only the
rise table's last band (30 of 14,689 clear near-table poses refused). The property is a test now
(`test_arm_geometry_edu1.py::test_the_position_floor_check_never_refuses_a_pose_the_meshes_clear`: 6000 draws in the
commanded band, 3953 clear, 0 refused, ~2 s; 200,000 draws in a scratch run, 132,248 clear, 0 refused).

**Fix round (header rows), 2026-10-19.** The Q5 sentence „Lernpfade gibt es nur am echten Roboter." plus a disabled
„Lernpfad" key in the studio header cost the simulator header a row (Sucher: 2 rows / 105 px at 1366–1680 px, main
1 / 59) and a shrinking note did not cure it, so (owner decision) the sentence moved into the simulator's dismissible
„Test im Simulator." notice (`SimScene`'s `noticeEl`, inline; closed, it goes too) and the header is main's again:
32 setups (8 window widths from 900 to 1920 px × real/simulator × leader bridge on/off), each measured on main and
on the branch, give main's rows and height.

**Fix round 3, 2026-10-19 (owner decision: the tip-rise table over the claw's full range).** A claw opened by hand
stays open after the re-lock, but `edu1_ik._TIP_RISE_TABLE` stopped at 0.9 rad, so wide-open touching Positions
were refused (up to 9.1 % per 0.1 rad bucket); it now runs to 1.5708 rad (the housing's 43.74 mm plateau from
1.40 rad): 0 refused in every bucket. The replay floor checks now credit the rise along the tool axis
(`motion.tool_tip_rise_world_z_m`), because straight up the larger rows let a tilted open claw replay into the table.
In the commanded band a tilted claw's take is judged more strictly too (13 of 300 random near-table takes newly
refused, each with claw mesh below the table). Accepted residual (owner decision): each check still judges one
point on the tool axis, so a tilted wide-open claw's blades can lie under the table; over 200,000 poses at
0.9–1.5708 rad 11,592 deep takes pass (12,992 before the round, worst 91 mm against 122) and no touching take is
refused (8,535 before), but under 60° of tilt slightly more pass than before (0–30°: 386 against 134 per 100,000).

### v2.33.0 (unreleased), 2026-10-20 — RunPod only, cheapest first; the cap and the wall publish and continue

Why. v2.32.0 shipped the RunPod ladder but measured, in production on 2026-10-20, that RunPod's v2 catalog reports Community availability WITHOUT data centres and answers the EEA-scoped Community query with an EMPTY list (50/50 entries), so `_try_runpod`'s „needs a non-empty data-centre list" meant the Community rung had NEVER placed a pod; production's EU Community stock was empty all day too. Owner decisions E29–E52 then: run RunPod only by default and keep Modal behind one Railway switch (`MANAGED_MODAL_RUNG`, no spend and no 4th-attempt surprise, E29–E31); place cheapest first — Community WORLDWIDE, then Secure in the EU GDPR data centres, then Secure worldwide (E42), so most trainings run on third-party hardware outside the EU; cap training time at 3.5 h per credit and, at the cap OR the 12 h wall, publish the newest checkpoint and let the student continue from a 7-day kept copy with a second credit (E32–E37, E43–E47); charge a lost attempt only up to its last saved checkpoint, in SQL (E45/E50).

What changed. WP-1 (dispatch): the Modal rung lives behind `MANAGED_MODAL_RUNG` (strict 0/1); attempt 4 uses the normal ladder unless the switch is on; the cap ceiling follows the ladder (43 200 s without Modal, 23 520 s clamped-with-a-WARNING with it, E43); `placement_steps` is one ordered (rung, scope) list per claim; the catalog is cached per (cloud, scope) and the worldwide call drops `countryCodes`; the placement guard judges only CUDA < 12.6 and records the data centre (the EU-verification code — `dc_regions`, `known_outside`, the unfiltered data-centre call — is gone); D1 skips a broken host by (cloud, card, data centre) on both clouds; a new `runpod_training/e2e/pod_key_check.py` is the E49/E51 own-pod key check across REST v2, REST v1 and GraphQL, a gate before `managed`. WP-2 (cap + continue, migration 050): `cap_training_attempt`, the 8-argument `finish_training`, `start_continuation_safe` (CALLS `start_training_safe`), `training_kept_checkpoints`; `cap_attempt` publishes through `_keep_checkpoint` (server-side `CopyObject` with a presigned-PUT fallback, a kept row whose window a retry never moves); `POST /trainings/continue` (owner-only, `is_mine`); a kept copy refused only on proof (re-hash for content, two attempts for a crash, review M3); `requeue_training` charges E50; the boot probe grows to 19/18/46. WP-3 (the page): `LIVE_COLUMNS` + the three granted columns, `continuationState` and `ContinueTrainingButton` („Fortsetzen" / „not_mine" / „expired" / …), the capped hero showing its real percent, and every doc.

Measurements. The local Supabase stack (Postgres 17.6.1.106, PostgREST v14.10): 050 applies and its self-check passes; its assertions print 30 PASS; the 049 assertion file run AFTER 050 prints 62 PASS + 6 FAIL + 1 ERROR (every one E50's charging change); the rollback is refused while a managed row is active, applies after draining, and 050 re-applies. The PL/pgSQL OUT-name trap (review m4): a function `RETURNS TABLE(training_id …)` with an unqualified `training_id` raises 42702 at CALL time though `CREATE` and pglast accept it — hence `o_training_id`/`o_remaining`. The E49 probe prints only `E49 ` lines and never the key or the canary. boto3 1.43 `copy_object` sends a body-less checksum-free `PUT` with `x-amz-copy-source` while `put_object` is aws-chunked with a CRC trailer (a shape R2 never saw in production) — so the fallback uploads through a presigned PUT.

What the worker did NOT need. The continuation reuses the worker's `start` → `resume` protocol unchanged (`_valid_start_answer` checks `resume.step` only, `_prepare_resume` never reads `resume.attempt_no`), so `training_handler.py`, the trainer image and the Modal deploy are exactly what v2.32.0 shipped; the handler hash did not move.

### v2.32.0, 2026-10-19 — Managed ACT training on RunPod

**Why.** A default ACT training (50 000 steps) cost about $3.0–4.4 on a Modal L4; on a RunPod Community GPU in the EU/EEA the plan estimates $0.35–0.55 (not measured yet). The owner decided to build now (D1) a ladder Community → Secure → Modal L4 (D2), resume a lost GPU from its last checkpoint (D3), fix the ACT batch at 8 (D4), keep every long-lived secret off the pods (D5, option B) and accept that a Community host can alter the weights it trains (D6). Inference stays on Modal.

**What changed on the way.** Plan v1 → v2 → v3, a verification pass and a review (`docs/plans/2026-10-14-runpod-training/`, gitignored), then owner rounds E1–E20: E1 moved the artifacts from Supabase Storage (the organisation is on the Free plan, 50 MB per file; a checkpoint is about 0.6 GB) to Cloudflare R2 with per-file presigned links; E2 made managed mode ACT-only; E3 hid „Worker" and „Speicher-Intervall" besides „Batch-Größe"; E4 skipped the benchmark phase and shipped Community on from day one, accepting the unmeasured scope of RunPod's pod key; E5–E9 set the local end-to-end stack, the $5 test budget and one release; E10 kept `save_freq` at 2 500 although a mid-epoch resume reshuffles the rest of that epoch; E11 a fixed German sentence for every managed failure, the host's text only in logs; E12 a crash after progress is a lost GPU; E13 the pod-key probe against its own pod only; E15 a 4 h training-time cap as a setting, raised to 6 h if the RunPod measurement is slow; E16 `/me/export` lists where each attempt ran; E17 pins the dataset to the commit its `v3.0` tag named at the start; E18 relaxed the EU guard for Community (refuse only a data centre known to be outside Europe), which turns D9's „EU only" into a request for Community; E19/E20 took every other review finding as proposed and turned the last review's minor notes into implementation notes.

**Measurements behind the rules (CPU, LeRobot 0.5.1, no spend).** An ACT checkpoint has 11 files, not 12 (no scheduler state). LeRobot saves no sampler state: a resume exactly at an epoch boundary is bit-identical, a mid-epoch one differs (153 of 234 tensors, max |Δ| 1.3e-4), reproduced independently by a reviewer. `train_config.json` is a code-execution path (draccus resolves `policy.type` against every registered config, `groot` loads remote code), so the resuming worker regenerates it with LeRobot's own parser and compares; the regenerated file equals LeRobot's apart from four keys it sets on resume, and a resume from the overwritten file is bit-identical at an epoch boundary. `config.json == train_config["policy"]` for fresh and resumed checkpoints. `--dataset.revision=<commit sha>` works for fresh runs and for a resume on an empty cache, and a sha that parses as a PEP 440 version would be read as a version tag (hence the unpinned fallback). Migration 047 (column-level SELECT without the token) was proven on a local stack against PostgREST and Realtime; 049's compare-and-set functions, the attach race, the claim release, the lease renewal, the restart trim and the rollback cycle likewise, every denial through privilege functions because a service-role-only function called under `SET ROLE` crashes the local Postgres image. The presigned PUT signs `content-length;content-md5;content-type;host` (boto3 1.43.107, offline).

**How it was built.** One implementation spec (revision 3, three reviews), three work packages on their own branches from `main` d5c3f37c, merged B → A → C: **WP-A** the database (047, 049, their rollbacks and hand-run assertions) and the cloud API (start, the dispatcher with its ladder and placement guard, the sweep and reaper, the worker routes, R2, the artifact validation, the publish with read-back, cancel / delete / export, the probe totals 18 / 16 / 44); **WP-B** the worker's managed mode, the generated training lock and its check, the trainer image and `trainer-image.yml`, the two Modal variants and the proof and end-to-end harness; **WP-C** the robot's processor allowlist (`chunk_engine.validate_processor_steps`, run first in `InferenceManager.load_policy`; S17 to the student), the Training tab (ACT hides three rows, the defaults reset, `status_note` under the hero, `queued` reads as starting, „Cloud" in the subtitle, `LIVE_COLUMNS` with `status_note`), the docs and `test_managed_training_lockstep.py`, which holds the worker, the API, the robot and the page to the spec's contracts. Two sentences of the frozen table (S1, S2) carry no word of the lint's German marker list, so the umlaut rule names them as its one exception instead of requiring a marker the contract text does not have.

**Open at the time of writing.** The free end-to-end checks ran and passed on a local stack (fake RunPod, MinIO, a fake Hub); the paid checks P1–P3b were skipped by the owner (E28, 2026-10-19), who runs the first managed training himself (DEPLOY.md 3b step 7), which decides the E15 cap and `EXIT_AFTER_FAILED_SELF_STOP`. Nothing ran against the live project or the real RunPod, R2 or Hugging Face org. `docs/KNOWN-ISSUES.md` carries the accepted residuals and the gates.

**Fix round, 2026-10-19 (verifier findings V2-1, V2-2).** `start` compared only the training lock's hash, so a release that changed `training_handler.py` but not the lock, with the manual Modal deploy forgotten, would have trained with old worker code on every Modal attempt although the docs promised a refusal: the worker now also sends the sha256 of the handler file it runs (its own `__file__`, the same bytes in the trainer image and on Modal), the API compares it with `training_handler_hash.py`, generated by the new stdlib `make_handler_hash.py`, and refuses a mismatch or a missing hash exactly like a wrong lock (`wrong_image`). The cost: both constants live under `cloud_training_api/`, so a handler or lock edit pushed to `main` deploys an API that refuses the release's trainer image until the next tag. Second, the managed host check's 30 GiB `/tmp` floor had also started gating the legacy Modal L4 and A100 functions, whose `/tmp` nobody measured; it now gates managed mode only, and both modes still print the free bytes.

**The same fix round, the API and 049 (V1-3, V1-6, V1-7, V2-3, V2-6, V2-7).** A Community host holding its token could write any step and a NaN or infinite loss onto the student's chart through `update_training_progress`; a managed row now clamps the step to `[0, total_steps]` and ignores such a loss. A requeue, and then (a later pass of the same round) an in-place-restart trim, left the loss of a step they had rolled back on the row (t43 ended `canceled` at step 0 with loss 54.3); the loss now follows the trimmed curve. `train_seconds_used` stayed 0 on a row ended by `finish {failed}` (t72/t75 had trained 7 min) and on a canceled one; `finish_training` and `complete_cancel_training` now add the attempt's seconds themselves, never for an attempt a requeue or end already counted. `ckpt-bad sha256` streamed the whole ~620 MB checkpoint through the API on every call, in the executor every Supabase call shares; the verdict is now remembered, single-flight, on its own pool. The reaper's database rule read every RunPod attempt in one query, which PostgREST cuts at 1000 rows; it now pages through the young ones only. And the API's `huggingface_hub` floated (`>=0.25.0` resolved to 2.2.0) while every API test stubbed it; it is pinned to the 1.23.0 CI installs, with one test against the real library.

**A re-check of that round (2026-10-19).** `end_training_attempt` also ends a `lost` attempt (the dispatcher's „finished?" step, a ready final found after a loss) and added the seconds it was passed, which the API computed again: claim, heartbeat, `requeue_training(…, 300)` → 300, then `end_training_attempt(…, 300)` → 600. It now adds nothing for an attempt that was already `lost` or `ended`, the rule `finish_training` and `complete_cancel_training` follow, and the API passes 0 for it as spec §4.2 step 1 always said. And the remembered `ckpt-bad sha256` verdict was keyed on the checkpoint alone, so a `kept` heard by one attempt answered every later one, although the checkpoint's PUT links stay usable for 900 s after minting and a same-length body with the same signed MD5 replaces an object with its size and ETag unchanged (so neither a link-expiry clock nor an ETag key was provably sound); the key now carries the asking attempt, every attempt hashes the checkpoint as it then is, and the cost stays one hash per attempt.

### Unreleased, 2026-10-13 / 14 — „Sucher": the student app's visual redesign

**Why.** The owner chose a new look for the student app from a series of shown directions: „Sucher", a light
device body (plates, keys, small lights, Doto readouts, one signal orange) with dark „Dunkelkammer" screens
wherever something is watched, Instrument Serif headings, Host Grotesk UI and a chronophotography trail of the
arm. Presentational only: hooks, slices, selectors, models, wire contracts, ROS calls, storage keys and every
German string stayed as they were, and the teacher/admin web build had to render exactly as before.

**How it was built.** A written spec with the owner's decisions, then a foundation agent alone (fonts, tokens, the
Tailwind branch, the `data-ui` scope switch, the primitives in `components/sucher/`, the EbUI hooks, the paper
toast, `UrdfTwin`'s `chronoTrail`), then two page implementers in parallel on their own worktrees (I1: rail and
shell, Start, Training, Inferenz, Daten, System; I2: Aufnahme and Roboter Studio), a foundation fix round (the
twin's warm screen and glass chips, `RobotIcon`'s reduced-motion prop, the dropped block glow), a fresh verifier
(FIX FIRST: the simulator's 2D table shrank from 321×198 to 191×117 px at 1440×900 and its reset key wrapped out
of the Objekt/Modus row, a long robot name cut by an ellipsis on the Start hero, the System IP readout cut, the Pi
rail with seven tabs overflowing at 861–920 px height, two texts under 4.5:1 on a well — `--ink-3` 4.29 and the
accent 4.04 —, icons instead of a light on the Daten card's hint line, the studio subtitle cut), a fix round
(D26–D33), a second fresh verifier (SHIP, four doubts), a last polish and docs round (D34–D35: the reset key's
focus ring, the Training `?cloud=1` notice from 3.07 to 4.84:1, these docs), and an icon cleanup: the sync badge
draws a light since Sucher, so `model/syncBadge.js` dropped the icons of its states and of the `record` overlay,
and the two registry entries only they named went with them (`cloudSynced`, the custom cloud-check tree, and
`syncUnknown`; 107 Lucide icons, three custom trees).

**Owner decisions D1–D35.** D1 the web dashboard stays as it is. D2 `tailwind.config.js` branches on
`REACT_APP_MODE`. D3 two-tone accent: `#B83E0C` fills and text, `#FF5B1F` primitives. D4 Start keeps its DOM order
(Activation → Token → Health) and places by grid. D5 italics only where tests allow. D6 the Aufnahme bar: children
≤ 54 px inside the unchanged 82 px budget, no shedding at 1440 px with three dots. D7 pinned tests: markup-only
updates with their intent kept. D8 System keeps the robot-type dropdown, restyled, with the selected type's
sprite. D9 paper toasts with react-hot-toast's own animation. D10 reduced motion stops every loop (one global
rule). D11 pointer-focus release on Key, RoundKey, Segmented, Stepper, the rail and every EbUI `Btn`, web
included. D12 contrast: gray-500 `#5F5B55`, rail labels in ink-2, no accent text on wells. D13 foundation first,
then two page implementers. D14 Daten goes to I1. D15 the chrono trail on the Start hero and the Aufnahme 3D
view. D16 the stepper's wheel only over the number. D17 robot icons as lazy WebP sprites. D18 fonts latin +
latin-ext, no preload. D19 film-strip frames with a check mark, no picture. D20 the brand mark on the rail only.
D21 the hero tick ruler dropped. D22 eyebrow numbers kept. D23 the minor fixes F12–F20 applied. D24 Blockly
blocks stay exactly main's (shapes, renderer, colours, fonts, fields, sizes); only the canvas, grid, toolbox
column and flyout around them are restyled. D25 the running block keeps Blockly's own highlight (the planned
orange glow dropped). D26 a cream arm in every student 3D view, the web build unchanged, trail ghosts still
distinguishable. D27 the simulator's table slab warm dark (`--su-scr-3`). D28 a long robot name on the Start
hero wraps to two lines, never an ellipsis. D29 the System address plate takes the full row below 1500 px, the
address is never cut. D30 no chrono trail on a software WebGL renderer, decided once at mount. D31 the
Code-Vorschau strip inside the editor plate and the Daten player's back control a Key; the focus ring stays
instant and the narrow Inferenz camera tile's label stays as it is. D32 the twin's lights stay; the cream arm's
mid-tones a little darker than the boards' render, accepted. D33 the studio subtitle at 1366×768 in the
simulator: two lines ending in „…", the full sentence in its tooltip. D34 the studio header may take two rows
at 1093–1280 px. D35 one last polish and docs round, then a short fresh re-check.

**Measured (the second verifier, the polish round).** Entry chunk +5.7 KB against main in the same build
environment (+5.0 KB after the icon cleanup), with 0 × `WebGLRenderer`, `URDFLoader` and CodeMirror's runtime
tokens in it; eight self-hosted woff2, no request to Google from the student build. The web build: the teacher
dashboard and class view 0 px different, the template editor 0 px at 1093 px and 14 px of ≤ 2/255 antialiasing at
1440 px; its CSS differs only by rules scoped under `data-ui` or unused. Blockly blocks pixel-identical (11
blocks: paths, fills, fonts, fields equal, crops ≤ 4/255). Aufnahme renders equal to main (2/s ready, 13/s in the
timed phases under the harness's 10 Hz feeder; `renderCount.test.jsx` green); the Daten player 0 renders per video
frame. Chrono trail: frame p95 10.1–10.3 ms against 10.3 without it on a real GPU; on SwiftShader 241.7 ms with
the trail against 58.3 without, hence D30. The spec's „0 frames 1.3 s after motion stops" (G12) counts from the
moment the twin VISIBLY stops, after its interpolation delay, and measured that way the trail stops ≈ 1.16 s after
the visible stop (1.35–1.37 s after the last joint message on the Start hero, 1.28–1.31 s on Aufnahme 3D, the twin
trailing the data by 0.15–0.22 s by design). The simulator's 2D table at 1440×900 is 332×205 px (main 321×198), at
1366×768 202×124 (main 167×103). Every measured text ≥ 4.5:1 (the lowest `--su-sig-text` on the body, 4.52).
vitest 290 files (16 new), 4 965 tests, 2 expected failures; seven existing test files changed (asserted markup
values, mocks and the two removed icon names only, each test's intent kept).

**Not this round (each with what would bring it back).** The teacher/admin web restyle (the owner asks; teacher
boards first); Blockly blocks in Host Grotesk or new block themes (the owner asks; a theme pass and the card
flyouts re-measured); a CodeMirror theme; a whole-session Episodenleiste and episode pictures in the film strip
(a `phaseModel` change, client-side frame capture); a „LÄUFT" label beside the running block; a training
progress bar on the Start page (training progress in `useStudentWork`); the hero tick ruler; robot-type cards on
System (a ~38-query test rewrite); a „6 Achsen" line on System (the agent's `/status` would need the axis
count); the Aufnahme mute key on the stage bar; a printed-toast animation; phone widths below 640 px beyond the
tokens; removing the unused 2 MB `PretendardVariable.woff2`; favicon, manifest and `theme-color`; screw-head plate
ornaments; Host Grotesk italic and font preload; committing the frontend harness.

### Unreleased, 2026-10-11 / 12 — Cloud-Inferenz: a trained ACT model on a Modal T4 while the arm stays at home

**Why.** Until now the Inferenz page worked only against the shared classroom Jetson: the student's own PC and the
Orange Pi carry CPU torch (`load_policy()` refuses without CUDA), and one ACT chunk on 4 CPU cores of the shipped
arm64 image costs 337–387 ms, so there was no local path. The owner asked for a second target, „In der Cloud": the
robot stays at the student's PC or Pi, the policy runs on a Modal GPU, observations go up and action chunks come
back, reliable on ordinary school internet, safe on an untrusted wire, cheap, German UI
(`docs/plans/2026-10-11-cloud-inferenz/`, gitignored).

**Step 0, measured before any code (2026-10-11, home line).** Unpinned Modal containers scattered over four
continents, so production pins `region` AND `routing_region` together (EU: TCP connect 32–43 ms vs 107–135 ms to
the default US ingress). Real 640×480 q80 frames (a pair ≈ 43 KB), 10 min at 2 Hz on an EU L4: HTTPS on an
`App.server` p50/p95/p99 101/162/217 ms, WebSocket 109/171/207 ms, both far under the p95 350 / p99 700 ms gate,
which is why the owner later took HTTPS only (O7'). A fp32 ACT chunk: T4 22.8 ms p50, L4 16.2, A10 11.6. A memory
snapshot of the imports brought a typical EU T4 cold start to ≈ 4 s, with 34–58 s outliers. Locally, ACT's
`select_action` keeps `predict_action_chunk[:, :15]` and postprocesses per step, so one whole-chunk postprocess is
bit-exact with 15 local `predict` calls (now `test_chunk_engine_parity.py`).

**The owner's decisions that shape it.** ≤ 60 simultaneous sessions, ≤ 20 T4 containers (A-Q1); students only
(A-Q4); „In der Cloud" first whenever the robot advertises `cloud_inference` (A-Q5); migration 048, since 037 and
047 are reserved (A-Q7); a hidden window or a reload ends the run (A-Q2, A-Q3); a live leader refuses the start and
ends the run, with the Leader-Schalter on the cloud panel (Q-A); Rule §2 unchanged, inference runs raw as locally
(Q-E); keep D8 (Q-D: after a hold only a fresh picture may end it). Q-N1, „the most secure and reliable method",
replaced a shared Modal proxy key with Modal SESSIONED servers, proven on a throwaway CPU app: no token or a junk
token → 401 and no container; `sessions.start()` mints a per-session edge token; every request of a session lands
on one container; Modal's proxy overwrites a forged `x-modal-server-session-id`; `sessions.terminate(token)` kills
the token at once. O7': HTTPS only, which removed the WebSocket route, the ping loop, the keepalive, the blocked-
transport probe and the transport switch everywhere. The owner's stop rule ended the spec rounds: after one more
targeted check, only a BLOCKER, or a MAJOR in a normal student situation, reopened the spec.

**What.** Five places, one contract (`tests/test_cloud_inference_lockstep.py`): the robot's
`physical_ai_server/inference/cloud_*` + `chunk_engine.py` and `StartCloudInference.srv`; the Modal app
`robotis_ai_setup/modal_inference/` (one file, prod/dev variant and snapshot flag baked at deploy, a Modal-free
`server_core.py` under it); the cloud API's `/inference/*` with a reserve-then-arm session lifecycle, a session
sweep and ONE terminate loop; migration 048 (`inference_sessions`, service-role only, four anon RPCs for the
container keyed by the connect token's hash AND the Modal-stamped session id, the edge token stored only
encrypted under an HKDF sub-key of `EDUBOTICS_HF_TOKEN_KEY`); the Inferenz page's cloud target; and the Windows
GUI's window-close stop, which runs BEFORE the token clear because that may sleep for 8.5 minutes. Two local-
inference bugs the cloud path relies on were fixed on the way (D19): a second START left the first run's timer
registered and firing, and a FINISH with silent cameras never tore down. The cloud API's Modal pin moved to
`modal>=1.6,<2` (`modal.Server` does not exist in 1.4); the training dispatch keeps its calls.

**How it was built and checked.** Three implementers on disjoint files from `a135bdde` (B: the shared core, the
Modal app and CI; C: the robot; A: the control plane and the page), merged B → C → A, then two fresh verifiers.
V2 (regression and delivery) rebuilt the Orange-Pi images (the new `[CLOUD]` gate; the image package byte-identical
to HEAD; the two LeRobot-only cloud tests 10 passed offline) and ran the real node against the real server core
on CPU in 24 cases: the leader refusal and end, FINISH/STOP, `netem` delay and loss, a dropping firewall, a proxy
302 and a frameless 401, the GUI's stop script verbatim, a node killed mid-run, and local inference unchanged
against 2.26.0. V1 (adversarial, security, real GPU) deployed the dev app on EU T4s with Modal 1.6.1 and settled
the facts the spec had left to a live run: `Authorization: Bearer <connect token>` reaches the container (D37), the
edge token's `Modal-Authorization` is stripped by Modal's proxy, a session id is `sd-` + a 26-character ULID, an
edge token a ≈ 740-character RS256 JWT, and the dev URL is exactly the predicted
`<workspace>--<app>-<class>.eu-west.modal.direct`. Its other numbers: the real engine 26–28 ms per chunk under load
and ≈ 45 ms for a lone robot (the T4 idles its clocks); 6 sessions on one container kept every gate but ran the
GPU thread at ≈ 97 %; a memory snapshot works on a GPU server (cold starts typically 3–6 s, 13–22 s without);
36 minutes on ONE session, 12 908 requests, all 200; 15 robots for 10 minutes on 5 containers, 0 holds; GPU vs
CPU max |Δ| 2.4·10⁻⁶; an 8192² SOF-patched JPEG and a 17-scan progressive JPEG refused before decode, container
memory flat; 048's assertions 58 PASS; no token in any API or Modal log. Fuzzing (91 599 codec inputs, 3 000
mutated frames over HTTP), 1 500 random schedule runs (0 D8 violations) and 36 mutants of the security and safety
lines (all killed) found nothing. Cost of the real-GPU round ≈ $3.

**The fix round (owner-answers-6, three fixers).** V1-1, the one MAJOR: 2 of 20 cold `sessions.start` outlived
the API's 120 s bound (135 s, 170 s; Modal was waiting for EU T4 capacity). Raising the bound to 300 s was
impossible (Railway closes a request after 300 s with no data flowing, and the reservation window counts from the
row's creation), so the owner chose: the bound stays 120 s, the API marks that 503 with
`"code": "gpu_not_started"`, and the page retries by itself at most twice, with the model list locked meanwhile
(„Cloud-GPU wird gestartet … bitte kurz warten.") and „kann einige Minuten dauern" in the waiting line. V1-2: 5
sessions per T4 (`max_concurrency=5`, `LRU_MAX_MODELS` 7). V1-3: every model load is followed by one zero-input
chunk on the GPU thread, so CUDA's ~2 s first use no longer lands on a robot's first observation (which was
dropped stale). V1-4: a deploy does not move new sessions off a warm container of the previous build, so every
inference deploy is followed by stopping the older containers and checking `server_sha` (CLAUDE.md Rule §6).
V1-5: the dev variant needs no `HF_TOKEN`, runs one session per derived token and allows 3 600 s. V1-7: the GUI's
unreachable sentence promises „nach etwa einer Minute", not 45 s. V1-8: a malformed reserve body is answered in
German. V1-9: the inference server's URL is resolved once at boot. V1-10: numpy and `fsspec` are restored after
the cu126 torch swap. V2-3: a client that disconnects mid-body ends its request quietly. V2-4: every frozen
camera is named. The fix round's Modal-side changes are proven by the next deploy, not yet on a GPU
(`docs/KNOWN-ISSUES.md`).

### Unreleased, 2026-10-11 — Roboter Studio UX round (mode frame, panes, Sammlung, Methoden, Vormachen)

**Why.** A step-0 live audit of Roboter Studio (a real app shell, a fake rosbridge and cloud, 92 BEFORE
screenshots at 1440/1366/390 px) showed that students could not tell the simulator from the real robot (the only
signal was a blue run-bar banner), that every pane had a fixed size (at 1366×768 only 18 px of the simulator's 2D
table were visible), that the Sammlung sat at the BOTTOM of the toolbox under a bare separator with „Aufnahmen"
blue like the static „Bewegung" category, and that a Python/Java student had no command reference beyond the
autocomplete list. The audit also found eleven defects the owner decided on as R0-1…R0-11: a code-mode toolbar
whose Rückgängig/Wiederholen/Ansicht/Export/Import/Theme acted on a null Blockly workspace (R0-1); a „Letzte
Speicherung" that showed the LOCAL autosave, „gerade eben" right after opening (R0-2); the simulator's two
banners eating the 2D table (R0-3); a card's play button switching to the simulator unannounced (R0-4); a
Vormachen window that was ~60 % empty space with a „Punkte" jargon review (R0-5); a reference block that said
„Ziel" for a Position (R0-6); „Benutzt in" rows that printed a block's `toString()` (R0-7); „Kalibrierung neu
starten" offered in the simulator (R0-8); a 3D twin whose first view was a 37.8× close-up at 1440 px (R0-9); a
flyout scrollbar line left in the workspace after the flyout closed (R0-10); and the Vormachen chooser's menu
clipped at the right edge at 1366 px (R0-11).

**What.**
- *A — mode frame and badge.* `WorkshopPage`'s root carries `border-4` orange (real) / blue (simulator) and
  `data-mode` on the existing element (no wrapper, no transform: TeachOverlay is `fixed`); `ModeBadge` („ECHTER
  ROBOTER" / „SIMULATOR") with a run dot that pulses only on a live link; a switch toasts once; the Vormachen
  card carries the orange frame and a static badge. Truth fix: `simEntryBlockReason` gains `realRun` (a real run
  that runs, pauses or starts blocks entering the simulator; not heartbeat-gated) and `simRun` covers paused and
  starting.
- *B — resizable panes.* One primitive, `layout/ResizeHandle.jsx` (a CSS variable on its parent, rAF during a
  drag, one commit per release/key/double-click, re-clamp of the COMMITTED value on a parent resize), in six
  places: editor↔dock, the dock split, editor↔simulator, 3D↔table, file list↔code, code↔Methoden.
  `layout/layoutPrefs.js` holds one literal-const reader/writer per key; six new MACHINE keys (13 in all).
  SimScene's 2D table is FITTED into its area from md up, the 3D floor drops to 160 px (S-3), the notice gets a
  close button and the run-bar banner goes.
- *C — the „Methoden" column.* `robot_api.py` gains JSON-only fields (`ApiParam.doc_de`, `returns_de`,
  `doc_de_java` on the 7 rows whose doc names Python, `example`/`example_var`, `TYPE_DOCS`) and a sixth artifact,
  `code/robot_api_docs.json` (`export_docs_json`; `_java_overload_specs` makes the overload enumeration data, the
  stub text byte-identical). Every example is checked by `code_rpc._validate_call`, `ast.parse`, and javac under
  exactly the Java starter's imports (the Greifobjekt example is fully qualified because the starter imports only
  `edubotics.Robot`, M3). The lazy `MethodenPanel` groups the commands like the toolbox (`methodGroups.js` reads
  `buildToolbox()`), fills examples with the student's own names, and inserts through
  `snippetLines({kind:'call'})`; `CodeEditor` explains a method under the pointer; the column docks, floats when
  narrow, or folds to a rail, remembered on the PC.
- *D — Sammlung.* The toolbox opens with „Vorschläge", the heading „Meine Sammlung" and the four groups, then
  „Bausteine" (a `ToolboxSeparator` subclass of kind `heading`); one colour source (`sammlungTabs.js`,
  Bewegungen rose); the object noun becomes „Bewegung(en)" and the static motion category „Arm" (S-1); 32-px card
  controls with tooltips, titles cut with „…" only when cut, a grey „nicht benutzt", accent teach buttons, ready
  „bewege zu" blocks, a simulator hint instead of the teach rows; the drawer opens a row as an accordion with a
  play button per row, empty states with creation buttons and „In 3D zeigen"; „Benutzt in" says „Schritt N in
  Hauptprogramm" / „main.py, Zeile 8" (R0-7); a reference block labels its kind (R0-6) through a field-instance
  `doValueUpdate_` wrap, because `blocks.append` loads with events disabled.
- *E — Vormachen in the header.* The chooser leaves the toolbar for the studio header, with its refusal visible
  beside it (`aria-describedby`); `MenuButton` flips to the inside of the viewport (R0-11).
- *R0-1/R0-2/K-1.* In code mode the toolbar's undo/redo act on CodeMirror (`commandsRef`) and the Blockly-only
  tools are hidden; „Letzte Speicherung" is the cloud save, judged by content against the last save's baseline
  (`baselineRef`, a scene change counts, M1a/M1b); Strg+S inside the code editor saves (owner decision K-1).
- *R0-5.* The Vormachen window is redesigned (content-sized, red record button, REC pill + progress to 2:00,
  review „Bewegung prüfen" without the action row, filled „Behalten" / „Als Programm einfügen", a labelled strip
  with a time axis, no point count) and what „Als Programm einfügen" wrote flashes for 2.5 s in both notations.
- *R0-9, root cause.* three's `FileLoader` coalesces a request for a URL already in flight WITHOUT calling
  `manager.itemStart`; the Startseite's twin was still fetching the same STLs, so the studio twin's
  `LoadingManager.onLoad` fired after the URDF text alone and framed a mesh-less arm. Evidence: with
  `edubotics_home_view` unset (hero twin mounted) the close-up reproduced at 1440×900; with the camera view (no
  hero twin) the framing was right; the canvas size was constant during framing. Fix: the framing pass keys on
  the twin's own `pendingMeshes`.
- *R0-10, root cause.* Blockly hides a scrollbar with the SVG attribute `display="none"`; Tailwind Preflight's
  `svg { display: block }` is a CSS rule and beats a presentation attribute, so the flyout's vertical scrollbar
  stayed drawn. Evidence: computed `display: block` with the attribute set, Preflight the only matching rule;
  `.injectionDiv svg[display='none'] { display: none; }` made it `none` (jsdom applies the same cascade, so a
  unit test pins it).
- *Plan corrections, re-derived from the code:* C1 the amber camera-mark stroke is CharucoOverlay's
  calibration dots, so `CameraFeedOverlay.jsx` was not touched; C2 MACHINE keys 7 → 13, not 12 (the dismissed
  sim hint); C3 RightDock set `--dock-w` on itself and had to stop; C4 `loadingManager.onLoad` was not a
  reliable framing pass (R0-9); C5 BlocklyWorkspace forwards UI events too, so `onChange` gains the event;
  C6 a 220-px 3D floor left no visible table, so 160 px / 0.40 and a fitted table; C7 every JSON-only string
  passes `_is_german`, and 7 rows need `doc_de_java`; C8 `Greifziel` is the nested `Robot.Greifziel`, so
  examples carry refs; C9 `JSON.parse` drops `.0`, so examples render by parameter kind with a lockstep test;
  C10 the `simRun` title said „Simulationslauf"; C11 `Field.setValue` fires a change event, so the kind label is
  set with `fireChangeEvent = false`; C12 an unregistered toolbox kind is skipped with a console warning, so
  tests that inject `buildToolbox()` register the heading.

**Measured.** Header (real fonts, `probe_header3.mjs`): at 1366 and 1440 px title, hint, badge, Vormachen with
its reason, „Abgeben" and the simulator toggle fit ONE row (52 px; 47 before) in every state; only the
LeaderToggle wraps it (85 px; S-2, accepted). At 390 px, before M2/M-1 the running badge ended at x 400–406 and
the right group was 570 px wide (clipped); after, every header element ends at x ≤ 374. Simulator stage at
1366×768: 18 px of a 407-px table were visible. After the round, measured in the live harness (width × height of
the fitted table, real fonts, default 40 % 3D share): 1366×768 165 × 102 px with the notice shown or closed,
1366×697 the same, 1440×900 211 × 130 (notice shown) / 305 × 188 (closed); after verification round 1's F3:
1366×768 167 × 103 (notice shown) / 261 × 161 (closed; 241 × 149 with an object selected), 1366×697 165 × 102
(the 120-px area floor binds; with the notice shown the column scrolls), 1440×900 321 × 198 / 415 × 256; the 3D
view is 672 × 169 px at 1366×768 and 712 × 222 px at 1440×900. Baselines on a135bdde → after the round:
vitest 238 files / 4268 passed → 257 files / 4588 passed (+2 expected failures both times); server tests
2830 → 2849 passed (22 skipped); `robotis_ai_setup` 2256 → 2260 tests (82 skipped with a JDK); the entry chunk
2 002 227 → 2 033 670 B, with CodeMirror, three, `export_docs_json` and the docs JSON's text absent from it.

**Review 1** (verdict NOT READY; all findings applied). M1a a simulator scene change counts as unsaved; M1b a
save sets a content baseline, because Blockly's late events made a counter end „Nicht gespeichert" after a
rename's save; M2 the header's right group shrinks and wraps below lg instead of being clipped at 390 px; M3
the Greifobjekt Java example is fully qualified and the javac test wraps every example with exactly the
starter's imports; M4 every breaking test listed with the branch that edits it, cross-owner rows included; M5
one worktree per implementer, merged I3 → I1 → I2 with two integration commits. m1 „Arm" folded in everywhere;
m2 `showBelowMd` keeps the dock split's handle on a phone; m3 the fitted table only from md up; m4 `useId`
above the early return; m5 no doubled quotes in „Benutzt in"; m6 a resize re-clamps the committed value; m7 the
flyout's simulator hint as three short labels; m8 dead autosave strings and fields removed, the R3-O3 sentence
replaced; m9 the marker key carries a highlighted Position's z; m10 the run dot pulses only on a live link;
m11 no phantom „forced forward" in the contract notes; m12 no window-level Strg+Y in code mode. The owner chose
S-1 („Arm"), S-2 (the leader-rig header wrap) and S-3 (160 px / 40 % / fitted table), and did not select the
over-building items O1–O3. **Review 2** added M-A (the kind label follows the NAME field instance, not change
events), M-B (the two resize strings arrive with their handles), m-1…m-9 and the owner's K-1 (Strg+S inside the
code editor). **Review 3** added M-1 (the header's left group wraps below lg) and m-a…m-g (owner: card titles
cut with „…", full name on hover and in the drawer).

**Verification round 1** (two verifiers, FIX FIRST, no blockers; the owner approved F1–F5). *F1, root cause
(pre-existing on main):* `@blockly/suggested-blocks` serializes by handing out its own `defaultJsonForBlockLookup`
and `recentlyUsedBlocks` and loads by adopting what it is given; `WorkshopPage::setUnsavedJson` dispatched that
live state into Redux, Immer deep-froze it, and from the first dispatch on every BLOCK_CREATE threw „Cannot add
property …, object is not extensible" in the plugin's listener, aborting Blockly's `fireNow` batch before
`BlocklyWorkspace::handleChange` saw it. A drag from the flyout still read „Nicht gespeichert" (its BLOCK_MOVE
arrived), but a paste, a duplicate and „Als Programm einfügen" left „Gespeichert", and an editor remounted from
the store's copy (tab switch, draft or version restore) was broken the same way. Fix: `detachedCopy` on both
sides of `BlocklyWorkspace`; `BlocklyWorkspace.storeCopy.test.jsx` (real Blockly, plugin and store) fails
without either copy. *F2:* in hand mode „Fertig" offers the home glide in the same moment the window closes and asks
for the insert flash, and the blurred warning (5 s countdown, then the glide) covered the editor for the whole
2.5 s; `HomeGlidePrompt::afterHomeGlide` now runs the flash once no warning or glide is on screen (both notations). *F3:* the split stage's 2D table sat at its 120-px area floor (165 × 102 px at 1366×768) because the
help sentence, the „Simulator zurücksetzen" row, the Objekt and Modus rows each took a row of the short editor
column; from md up the reset button now shares the Objekt/Modus row and „Tisch leeren" the help/selection slot,
and the table takes the rest (numbers under „Measured" above). *F4:* `pin`'s z said „Wie hoch über dem Tisch" and its
example pinned 5 cm up, but `destination_pin` stamps `plane_tracked` and `motion.resolve_destination_z` answers
the table height at (x, y) wherever one is known (every calibrated rig, always the simulator); the z text now says
so and the example pins at 0.0 (`robot_api_docs.json` regenerated; stubs and `robot_api.json` unchanged).
*F5 (robustness):* (a) a store-change relabel is pinned to fire no KIND change event and no undo entry, and
`destinationRefKind.test.js` waits for Blockly's own rAF → setTimeout chain instead of a fixed 40 ms (it flaked
under the full suite); (b) a click on a pane divider commits nothing (`ResizeHandle::endDrag` used to persist a
squeezed width); (c) a Methoden line is exactly one statement (`codeInsert::callLines` let
`robot.home(); import os` through); (d) the code file list and the Methoden column share one budget, so the
editor keeps 320 px (`CodeWorkspace::paneMax`, `ResizeHandle`'s `bounds(rect, handle)` and `boundsKey`); (e) the
save status reads „Wird geladen …" while a picked program is fetched instead of the previous program's state.

**Verification round 2** (two fresh verifiers, FIX FIRST, no blockers; the owner approved G1–G2 and had the four
minors recorded as open risks R19–R22 instead of fixed; one fresh verifier then gave SHIP). *G1, a regression F3
introduced:* crossing md with the simulator open (a half-snapped window maximised) left the table at 51 × 31 px,
because `SimScene`'s narrow and wide layouts order the editor pieces differently, React reuses DOM nodes by
position, and the fit effect (deps `[isSplit]`) kept observing the node that had become the help row. The table's
wrap is now state set by a callback ref (`tableWrapEl`) and the effect is keyed on it, so 700 → 1366 × 768 reads
261 × 161 like a direct mount. *G2:* `BlocklyWorkspace.storeCopy.test.jsx` waited a fixed 30 ms for Blockly's
`requestAnimationFrame` → `setTimeout(fireNow, 0)` delivery and failed in 1 of 3–5 whole-suite runs; it now uses
the ordered flush F5a introduced (0 of 42 under heavy CPU load, against 7 of 30 for the old flush). Final figures
on the branch: vitest 258 files / 4611 passed (+2 expected failures), server tests 2850 passed (22 skipped),
`robotis_ai_setup` 2260 tests (82 skipped with a JDK), the entry chunk 2 035 586 B.

### Unreleased, 2026-10-07 — the amd64 server image ships no torchcodec (release 2.27.0 blocker)

**Why.** After PR #35 merged, `docker-publish.yml::smoke-test (amd64)` failed in the new Daten 2.0 edit-engine
smoke: its training-style `LeRobotDataset[...]` read uses LeRobot's DEFAULT video decoder, which in the amd64
image was torchcodec 0.10.0, and that cannot load there (`libtorchcodec_core6.so: undefined symbol
_ZN3c1013MessageLogger6streamB5cxx11Ev` under the `torch==2.7.0+cpu` swap; no `libavutil` for FFmpeg 4/5/7/8).
The thin Dockerfile meant to remove it („mirrors the Modal worker") but uninstalled it BEFORE `pip install
lerobot[pi,smolvla,peft]==0.5.1`, which depends on torchcodec on linux x86_64 and put it back. The opi and
Jetson images are aarch64, where LeRobot does not pull it, so every arm64 verifier and smoke passed. The
product's own decode (`v3_surgery.verify`) always passed `backend='pyav'` and was not affected.

**What.** The uninstall now runs after the lerobot install; the seam step asserts torchcodec is absent and
`get_safe_default_codec() == 'pyav'` (the decoder Modal training reads with). Proven on the published amd64
image `physical-ai-server:261b4d7` under emulation: as shipped the new gate fails with its message and the smoke
reports the four torchcodec failures; after `pip uninstall torchcodec` the gate passes, `daten_smoke.py` is
`ok` with no failure, and the three LeRobot-only test files pass 66, 0 skipped.

### Unreleased, 2026-10-06 (latest) — owner decision N7: the Aufnahme form starts public

**Why.** Owner decision N7 (2026-10-05, Daten 2.0): the cloud training reads a dataset with the platform
token, which cannot read a student's private repo, so a recording made with the defaults must be public
to be trainable. The owner was told that classroom video is then public on the internet by default and
accepted it. The implementation session's permission policy had refused the change; the owner then
gave the conductor explicit permission to make it.

**What.** `taskSlice.defaultTaskInfo.privateMode` `true` → `false` (it had started private since
2026-08-31). The wire default `TaskInfo.msg` `bool private_mode true` is unchanged and must stay. The
adopt gate in `useRosTopicSubscription` is unchanged: another student's task never sets this student's
switch, now in both directions (a new test feeds a foreign PRIVATE task). Tests: the form starts public;
`signedOut` brings it back to public; `taskSlice.record.test.js` reads the new default. vitest 238 files,
4264 passed + 2 expected failures. Datasets already on the hub keep their visibility.

### Unreleased, 2026-10-06 (evening) — Daten 2.0 fix round 3: the R2 minors

**Why.** The targeted verification of fix round 2 passed with five minors (R2-1…R2-5,
`docs/plans/2026-10-05-daten-2/verify3t-findings.md`, gitignored); the owner had all five fixed, one
fresh fixer per side (`feat/daten-2-fix3-robot`, `feat/daten-2-fix3-page`).

**What changed.** R2-1: `HUB_CHANGED_SINCE_CHECK_DE` promised that „Beide behalten" keeps deletions
deleted also for a dataset without a sync record, where it is the union and a deleted episode came
back (hub 7 episodes); the sentence now promises nothing about it and sends the student to the Daten
tab, whose per-dataset tip says it (robot string, the page's pin in `finishModel.test.js`). R2-2: a
raw `keep_both` on a dataset whose own record already named the hub head ran the union and committed
a deleted episode back; `node_service._keep_both` refuses it `stale`, re-checked in the job after
the download. R2-3: nginx's `error_log` format is fixed and ends in `referrer:`, so the round-2 claim
„0 tokens in either log" was wrong for a Referer naming a Daten URL sent by hand to another failing
location (measured: `/video/stream` with web_video_server down logs the token, its access line is
redacted). `location /daten-api/` now answers `Referrer-Policy: no-referrer` in both manager configs
(and re-declares the other three security headers, measured on 200, 403 and 502 through nginx
1.27.5), so a document opened at a token URL sends no Referer; the hand-made case is documented as
the residual. R2-4: a Daten upload during that dataset's recording answered the crash-marker sentence
(„… Lösche ihn …"); `node_service._upload` checks the live `record` lease first. R2-5: `CLAUDE.md`
now says that ANY local change before the Daten tab first sees a dataset identical to its hub copy
leaves it without a sync record, not only an edit before the remember step ran.

**Numbers on the page branch.** React 238 files / 4266 passed + 2 expected fail, twice (fix round 2:
4262; the four new tests are the `/daten-api/` header set per config and its teeth, each mutation-
checked); eslint clean; the production entry chunk has no CodeMirror or three.js runtime token (the
only `src` change is a comment); `nginx -t` clean on both configs (nginx 1.27.5).

### Unreleased, 2026-10-06 (later) — Daten 2.0 fix round 2: the minors after the targeted verification

**Why.** Both targeted verifiers of fix round 1 passed with minors only (T1-1…T1-4, T2-1…T2-6,
`docs/plans/2026-10-05-daten-2/fix-round-2.md`, gitignored); the owner had them fixed by one fresh
fixer per side (`feat/daten-2-fix2-robot`, `feat/daten-2-fix2-page`), with T2-1 decided as „remember
the state first".

**The robot side.** A dataset uploaded before Daten 2.0 has no sync record; deleting an episode then
read „Hier und online verschieden", and the default „Beide behalten" (no base: the union) brought the
deleted episode back (T2-1). The sidecar now writes the record of such a dataset in the background
the first time a decision proves it identical to its hub copy (`hub_sync.remember_identical`, every
file hashed against the hub, under the stage lock), so a later edit reads „Hier geändert". The media
queue was shallower than the connection cap, so 2 of 20 and 12 of 30 cold parallel thumbnails were
refused with 503 once fix round 1 removed the accidental backlog throttle (T2-6); it is now as deep
as the cap (`MEDIA_QUEUE_MAX` = `MAX_CONNECTIONS` = 32: 20 and 30 cold thumbnails and 30 cold clips
all 200 through both manager configs). `stage_lock` re-opens its lock file on every attempt and waits
up to 1 s, so the remember step never refuses an edit, a download or a delete. The upload refusals
no longer speak of an online version a never-uploaded copy does not have, and an upload refused
during a recording says so instead of naming editing (`BUSY_RECORD_UPLOAD_DE`, T1-3). Two
account-lookup guards no test caught are pinned (T1-2). Spec §E2 states the whole local gate before
`create_repo` for a new repo. Suites on that branch: `robotis_ai_setup` 2324 (venv 3.12; 5 tkinter
errors, 67 skipped) and 2251 OK / 83 skipped (python3); server pytest 2983 / 20 skipped (3.12) and
2830 / 22 skipped (python3 without PyAV); the thin opi image with every gate, `daten_smoke` ok, the
in-image LeRobot step 66 passed.

**The page side.** nginx still logged link tokens: a request rejected before a location is picked
(a header too large) went to the access log with its whole request line, a Referer naming a Daten
URL was logged verbatim, and every error of the `/daten-api/` location (a refused method, the sidecar
down) carried the request line into the error log (T1-1; measured with the real nginx image: 13
access and 9 error lines with a token over 31 request shapes). The location's errors now go to
`/dev/null` and the server logs in a token-free format; afterwards no token in the access log and
none in the error log from the page's own requests, through both manager configs and the real
sidecar, and each half alone lets its lines back. (Corrected in fix round 3, R2-3: a Referer naming a
Daten URL, sent by hand to ANOTHER location that fails, still reaches the error log.) A dataset that
crashed while its player was open still offered „Jetzt hochladen" and every tool (T2-2); the player
now shows its card's state for a live, crashed or broken dataset and opens again only after the
robot's re-read. A copy fetched from Hugging Face read „–" for all four numbers during the download
(T2-4) and now shows the fetch dialog's numbers. `Number(null)` is 0, so an online card the hub could
not read just now read „Episoden 0 · Dauer 0:00", and the 5 s hint poll turned its badge into a
confident „Nur online" (T2-5); unknown numbers are „–" everywhere, the compare and fetch dialogs
included, and the card keeps „Online-Stand unbekannt". „Beide behalten"'s tip said deleted episodes
stay deleted also for a dataset without a sync record, where the merge is the union (T2-1, page
half); such a dataset gets its own sentence. `CLAUDE.md` now describes the guarded commit's order for
a new repo, the node's background account lookup, the old page's upload under the Daten lease and the
remember step (T2-3). Each with its test (vitest, mutation-checked) and, through the harness in a
real browser, T2-2 (a recording into the open dataset, the node killed mid-way), T2-4, T2-5 and the
keep-both tip.

**Numbers on the page branch.** React 238 files / 4262 passed + 2 expected fail, twice (fix round 1:
238 / 4224); eslint clean; the production entry chunk +2.7 KB raw (+0.8 KB gzip) against fix round
1's head, no CodeMirror or three.js runtime token, the same three modulepreloads; `nginx -t` clean on
both configs.

### Unreleased, 2026-10-06 — Daten 2.0 fix round 1: what the two verifiers found

**Why.** Two fresh verifiers ran the integrated `feat/daten-2` (one against the real Hugging Face, one
through the page in the spec's harness) and the conductor ran every suite; the owner approved fixing
every finding (`docs/plans/2026-10-05-daten-2/fix-round-1.md`, gitignored), removing the Aufnahme
page's own refusal of a Start whose dataset still uploads (V2-3) and running the LeRobot-only engine
tests inside the built images (C-3). Two fixers worked in parallel: the robot side
(`feat/daten-2-fix-robot`) and the page side (`feat/daten-2-fix-page`).

**The robot side.** The sidecar listened with socketserver's backlog of 5 against 32 allowed
connections: on Linux a burst of thumbnails overflowed the accept queue (SYN retransmits, 1–2 s for
part of them) and the connection-cap test failed (V2-1); it now listens with twice the cap, at least
64. A token change during a download was sometimes reported as an internal failure, because the
worker's result line landed behind snapshot_download's unfinished progress bar on the merged pipe
(V1-1); every protocol line is now one newline-first write and the reader finds the last marker
anywhere in a line. A Python without PyAV aborted the whole server pytest collection (C-1); the
dependent modules skip through `pytest.importorskip`. The LeRobot-only tests run in the smoke-test
of both server images (C-3); fifteen guards no test caught are pinned with mutation proofs, and every
anchored id rule became a full match (V1-2); waiting tests fail within a per-test limit instead of
hanging (V1-3). The old page's `/huggingface/control` upload takes the Daten `upload` lease, and a
broken never-uploaded dataset is refused before any hub repo is created (V1-6). One transient failure
reading an online dataset's `info.json` no longer hides its card (V2-10). A raw „Beide behalten" or
upload on a partner's dataset is refused `namespace` at once (V2-16). `HUB_CHANGED_SINCE_CHECK_DE`
says what „Beide behalten" keeps (V1-5). The harness: the fake hub answers the sidecar's raw file GET
(V2-17), `realhub_pc2.py` judges `.cache` relative to the dataset (V1-4).

**The page side.** A never-uploaded dataset's upload dialog showed no visibility line, because the
robot's `hub: null` + decided `local` was read as „could not ask" — a public repo appeared without the
student being told (V2-2, N7). „Neue Aufnahme" → Start with the same task stayed disabled for the
whole previous upload (54 s measured), so R-8's wait could not be reached from the tab that had just
recorded (V2-3); measured after the fix through the page: Start enabled at once, „Wartet, bis das
Hochladen fertig ist …" from 1 s, „Dauert länger als gewohnt …" from 9 s, recording after the first
upload, two single commits. `daten.css`'s page reset (0,1,1) beat every button class: dark ink on teal
(3.8:1) and danger buttons without red (V2-4; now `:where`, measured white 600 on teal, 4.85:1, 13 px and 12.5 px small).
Toasts after a job read the library ref one render behind the re-read they awaited: deleting from an
uploaded dataset said only „2 Episoden gelöscht." (V2-5), and the „Beide behalten" toast named the
count from before the job. The page kept the last busy kind per id (C-2). A failed online list showed
„… wurde noch nicht geprüft" (V2-9). A dataset without a display name proposed „omx_f_deckel gesamt" →
`omx_f_omx_f_deckel-gesamt` (V2-11, merge and split). The crashed card carried „Hier geändert – nicht
hochgeladen" (V2-12). The conflict card's ⋮ wrapped onto its own row (V2-13). After a whole delete
the „Nur online" card read „–" (the robot's re-read of one id carries no numbers), the download card
could say „0,0 MB von 4,5 MB 2 %" and fell from 100 % to 0 % when the tmp was swapped in, and the
header said „0 Datensätze" while loading (V2-14). The banners and the newerWarn dialog had no counts,
and the conflict's „Online-Version laden" dialog was titled „Neuere Version laden?" (V2-15). The
„Beide behalten" tip promised every episode (V1-5). The 30-minute link tokens reached nginx's access
log (V1-6). Each with its test (vitest, mutation-checked) and the touched screens through the harness
(Playwright: computed styles, the ⋮ position on every card variant, the dialogs, the banners, the
toasts, the delete and download sequences sampled every 30 ms).

**Numbers on the page branch.** React 238 files / 4224 passed + 2 expected fail, twice (integrated
branch 236 / 4165); eslint clean; the production entry chunk +3.5 KB raw (+1.2 KB gzip), no
CodeMirror or three.js runtime token; `nginx -t` clean on both configs; `robotis_ai_setup/tests`
2218 OK (python3, unchanged). The Aufnahme form still starts private (N7, the owner's own change).

### Unreleased, 2026-10-05 / 06 — Daten 2.0: the Daten tab rebuilt as a library and a player, on a lossless edit engine and a guarded hub sync

**Why.** The old Daten tab took typed folder paths, re-encoded every edit through a private LeRobot
helper (KNOWN-ISSUES Q1), mixed models into a dataset tool and could not show an episode. The owner
asked for Cyclo's review and edit options in our design language, approved a clickable mockup first
(D7) and answered 14 scope questions (D1–D14) plus four review rounds (`docs/plans/2026-10-05-daten-2/decisions.md`,
gitignored). The ones that shape the page: ONE list of the student's datasets on the robot AND on
Hugging Face, pulled on demand, with six sync badges (D8, N1); the student's own account plus the
CURRENT workgroup's members, as UI scoping only (D2); datasets only — models stay in Inferenz (D5); a
frame-accurate player with all cameras on one clock, joint charts (follower state vs leader action)
and a 3D replay with a translucent action ghost; hints per episode that never block; delete by
marking or by typed numbers (D9), split (D11), merge with a compatibility check, „Ganzen Datensatz
löschen" (D1); „Von Hugging Face holen" by repo id (D12); „Beide behalten" as the default of every
conflict; and D14, a stale local copy at recording start that silently rolled back a hub dataset
recorded on another PC, fixed this round („load newer first").

**What was proven before code, by running** (spec §0, P1–P35; the prototypes live in the spec's
appendix). Stream copy at episode boundaries is lossless through LeRobot 0.5.1's public API (every
frame of every kept episode decodes at `from_timestamp + i/fps` within 1e-4 s, pixels equal) and 77×
faster than today's re-encode (0.40 s vs 30.72 s for 20 × 20 s, two cameras; the re-encode was 0/34
bit-exact, PSNR 45.4 dB). Seeking to `i/fps` landed one frame early 52/300 times in Chrome; to
`(i + 0.5)/fps` 0/300 on both cameras, also through the real manager nginx (P6, P9). Two cameras
paired by vsync stay at 0 frames apart at every speed, and rate nudging made it worse, hence hard
resync only (P7); after `ended` the shown frame can be 1–2 short, so the player seeks to the last
frame itself (P8). rosbridge answers an unknown service in 27 ms, which is how an older image is
named (P10). The hints flagged 32 of 489 real OMX episodes (P12). The sync model and the guarded
single-commit upload passed 28/28 scenarios against a fake hub running huggingface_hub 1.23's own
`create_commit` (P16), the two-PC overlap race lands exactly one commit in both orders (P17), and
„Beide behalten" is a three-way merge that brings back no deleted episode (P18). What was NOT run: a
write to the real Hugging Face (§K.11 RH0 is the verifiers' first step), real WebView2/Firefox/Safari
playback, real camera bitrates, an Orange Pi's CPU and storage (rig gates D-R1…D-R5).

**The robot half (`feat/daten-2-robot`).** Edits are one engine, `data_processing/v3_surgery.py::assemble`:
stream copy at episode boundaries through LeRobot's public `LeRobotDatasetMetadata` writer, one
decode-order cutter, only LeRobot's default layout and every path confined (a dataset that names its
own `video_path` made an unchecked engine REWRITE another dataset's videos: 7/7 such attacks are
refused, P19), seven merge checks, a verify that sees the physical row order and the per-episode
statistics, a journal for split and a three-way „Beide behalten". The private
`_copy_and_reindex_videos` monkeypatch and its Dockerfile assert are gone (Q1 closed). The sync
model (`dataset_sync.decide`) is one decision for the badge, the Start and the upload, kept in a
sibling record per dataset. Every dataset upload is one `create_commit(parent_commit=…)` after the
local gate and per-file `preupload_lfs_files`, read back because huggingface_hub's no-op path returns
main's head with no parent check; `v3.0` follows main only while main holds our data;
`upload_large_folder`, the unguarded `push_to_hub` fallback and the orphan sweep after it are gone for
datasets. D14: the Start asks the hub about a complete local copy, loads a newer version first and
refuses a conflict; an unreachable hub no longer refuses a Start (`OFFLINE_START_DE`; the upload
decides). New processes: the read-only sidecar (`daten/http_server.py`, `nice -n 10`, no ROS, no
LeRobot), the ONE download worker (`daten/download_worker.py`, xet off, its own token watch) and the
node's `DatenService` (`/daten/command`, `/edubotics/daten_state`, leases, jobs, boot recovery).
`get_huggingface_user_id` returns the account only, so nothing is recorded into or uploaded to an
organisation any more. CI: `python-tests` installs `pyarrow==25.0.0 av==15.1.0
huggingface_hub==1.23.0`; `docker-publish.yml::smoke-test` runs `daten_smoke.py` in the amd64 and opi
server images against the real LeRobot 0.5.1 writer. At that branch's head: the `test_daten*` files
90 tests OK, the deps-free suite 2218 OK (83 skipped), the server pytest suite 2946 passed / 18
skipped; the rebuilt image's package byte-identical to the staging tree. The one write the round
could not run is a write to the real Hugging Face (D-R5).

**The page half (`feat/daten-2-page`).** `pages/EditDatasetPage.js` is a thin shell around
`components/Daten/` (library, card, merge panel, player, dialogs); the logic is eight hooks under
`features/editDataset/hooks/`, the decisions pure models under `features/editDataset/model/`, every
German string one module (`datenCopy.js`, the approved mockup's copy with the owner's N4 corrections),
and the wire constants a verbatim copy of the spec's shared table (`datenContract.js`). The old
section's components and `constants/commands.js` are deleted. The player's clock is the video
(`requestVideoFrameCallback`, a rAF + virtual-clock fallback), published through refs: measured with
the `REACT_APP_DATEN_RENDER_PROBE` build key, 100 driver frames re-render none of `PlayerView`,
`Stage`, `Transport`, `JointCharts`, `EpisodeList` (mutation-checked: a per-frame `setState` makes the
test fail). `UrdfTwin` gained `poseSource` (a recorded pose plus its own ghost clone). The Aufnahme page
names an upload of the same dataset while a Start waits (one boolean, subscribed only in STARTING:
30 status messages → 0 renders), replaces a stored organisation Benutzer-ID by the account, and
stops adding „später hochladen" after a sentence that already points at the Daten tab.
`useRosTopicSubscription` no longer toasts a Daten-started transfer on the Daten page, never registers a
model upload or a private Daten upload, and skips the registration-failed toast while the finish
card shows that repo (closing the round-7 item). Both manager nginx configs gained
`location /daten-api/` (GET/HEAD, token-gated by the sidecar, `nginx -t` clean on both); the cloud
gained `GET /me/group-members` (the caller's workgroup only, three keys per member, 30/min per user).
The tab is `hardwareOnly`.

**Numbers at the page branch's head.** React 236 files / 4165 passed + 2 expected fail (main: 225 /
3888 + 2; 11 new test files); eslint clean over `.js,.jsx`; the production build's entry chunk holds
no CodeMirror (`cm-content`, `cm-scroller`) and no three.js (`WebGLRenderer`, `URDFLoader`) runtime
token; cloud API 498 tests OK (main 487; `test_me_group_members.py` +11). One full-suite run saw
`StudentProgramsDrawer.test.jsx` time out on a lazy import under load and pass alone and on the
re-run (a file this round does not touch).

**Not done in this round, deliberately or by refusal.** Owner decision N7 (the Aufnahme form starts
PUBLIC) is not in the code: the implementation session's permission policy refused a change that
makes recordings public by default, so it is left to the owner (KNOWN-ISSUES, Daten 2.0 entry). No
version bump.

### Unreleased, 2026-10-04 (later) — students write no table directly (046), and the verification's small fixes

**Why.** Verifying the token review, the owner confirmed on the live project that role `authenticated` still held
INSERT/UPDATE/DELETE on `public.trainings` with own-row write policies, and that `datasets`, `workflows` and
`tutorial_progress` carried own-row write policies too (`anon` holding the same table grants, stopped only by RLS). Credits are
derived from `trainings.status`, so 044 had closed only one of two „free GPU time" paths; its header and KNOWN-ISSUES read as if
it had closed the hole.

**What was measured, and what changed.**
- *The hole, reproduced.* On the local `supabase start` stack (Postgres 17, migrations through 045), inside a rolled-back
  transaction as `authenticated` with a student's JWT claims: an own training `UPDATE … SET status = 'canceled'`, a `DELETE` of
  another own training and a `datasets` INSERT of a foreign `hf_repo_id` all succeeded.
- *The audit before the revoke* found no legitimate request-role writer of the four tables: the cloud API builds only the
  service-role client; every SQL function that writes them is SECURITY DEFINER owned by `postgres` (queried from `pg_proc`, not
  grepped); the triggers on them are SECURITY INVOKER `touch_*` (NEW.updated_at only) and the definer snapshot trigger; FK cascades
  run as the table owner; the Modal worker's only call is `update_training_progress`; Jetson/Pi agents and the GUI make no
  PostgREST call; the SPA (both builds) reads trainings and only subscribes to the other three.
- *046* revokes INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES and TRIGGER from `anon` and `authenticated`, drops the twelve write
  policies, and checks `has_table_privilege` afterwards (a PUBLIC `GRANT INSERT ON public.datasets` made the migration abort and
  roll back, measured). Assertions: 27 PASS before and after rollback → re-apply twice; after each rollback the grants, policies,
  publication and policy comments diff byte-equal to the pre-046 snapshot; 043/044/045's assertions stay 12/16/12 PASS on top. A
  teeth run of the 046 file against the pre-046 database failed 22 of its checks.
- *042, 043, 044, 045 on a real stack.* All four sets of hand-run assertions were run on a real `supabase start` stack (Postgres 17,
  migrations through 045 applied with psql as `postgres`): 042's 19 PASS before and after its rollback and a double re-apply, then
  043 12 / 044 16 / 045 12 PASS. 042's migration file is applied in production and is not edited; its header still says it was not
  run on such a stack — this entry is the record.
- *Small fixes.* (a) A token set the node REFUSED (busy, bad shape, failed write) cancelled the queued clear and left the previous
  student's token in place; only a written (or already stored) token cancels it now, and a clear re-queued because the robot
  turned busy inside the tick is kept. (b) The GUI's closed-window line said the token waits for the next login; it now says the
  robot removes it by itself. (c) The account-switch note says what 043 does. (d) A fine-grained token passes with ANY `repo*.write`
  permission, not only today's two names. (e) Every busy sentence names the recording, the upload, the download and the list
  fetch; a py↔js test holds all five to the four causes. (f) 043-045's headers record the real-stack run. (g) The Aufnahme token hint
  shows only while no Benutzer-ID is on screen.

**Still open.** `jetsons` and `workflow_versions` keep request-role write policies (KNOWN-ISSUES); nothing here ran against the
live project, on a rig or with real fine-grained tokens.

### Unreleased, 2026-10-04 — the review of the per-student Hugging Face token (043-045, S1-S3, items a-k)

**Why.** A zero-trust review of #33 (042, the token stored with the account) found three owner-level questions and a list of
smaller defects. The owner decided: refuse fine-grained tokens that provably cannot write (S1), make the encryption key a required
boot secret with a non-blocking Aufnahme hint for an undecidable account state (S2), count the proven account name as a second
dataset anchor (S3), and close the `public.users` column hole the 042 audit had found but not fixed.

**What the review measured, and what changed.**
- *The users hole was real.* On a scratch `public.ecr.aws/supabase/postgres:17.6.1.106` (the image the local stack uses), with the
  guarded baseline and every migration through 042, an `authenticated` own-row `UPDATE public.users SET role = 'admin',
  training_credits = 999` returned the new row. The owner confirmed the same grants and policy on the live project. 044's BEFORE
  UPDATE trigger refuses it (42501) for `authenticated`/`anon`; the audit of every function that writes `public.users` (five
  SECURITY DEFINER service-role-only RPCs in the baseline, 042's writer) and of the SPA (no `.from('users')` write) showed no
  legitimate path writes those columns as a request role. The guard is SECURITY INVOKER on purpose (`current_user` must be the
  request role) and revoking EXECUTE on it from `authenticated` does not stop it firing (assertion T7 runs as `authenticated`).
- *PATCH /me's 409 was not atomic,* and 042's header claimed the users-row lock made it so: PATCH /me never took that lock. Rule 2
  of the same trigger (P0044, every caller) closes it in SQL; a two-session run (an UPDATE arriving while the writer held the row)
  ended P0044 with the proven name kept.
- *Verify could resurrect a removed token:* its re-read and the writer's unconditional upsert left a gap. 045 adds
  `p_expected_fp`, compared under `SELECT … FOR UPDATE` on the credential row (DELETE takes no users-row lock, so the users lock
  alone would not have closed it). Both race orders ran in two psql sessions; the token was gone both times. The six-argument
  overload is dropped (one overload, no PostgREST ambiguity); the probe names the seventh argument.
- *The whoami call had no request timeout:* `HfApi.whoami` sets none, so a black-holed connection left a thread nobody reaped
  behind the 10 s `join`. It is a direct httpx GET of `/api/whoami-v2` now, with the same classification.
- *Fine-grained scopes ARE in whoami.* KNOWN-ISSUES said detecting a read-only fine-grained token "needs a Hub call with side
  effects". The Hub's own OpenAPI document (`/.well-known/openapi.json`, `GET /api/whoami-v2`) types
  `auth.accessToken.fineGrained.scoped[].{entity{_id,type,name?}, permissions[]}`; huggingface.js's `api-who-am-i.ts` simply omits
  the block. The check fails open on any shape it does not recognise.
- *A false „taken over" flash after every push:* `syncPushed` set `lastOwnFp` before any state showed the token. Setting it only on
  observation was tried first in thought and rejected — the existing multi-client simulation (`syncDecision.test.js`) records that
  observation-only diverges (80 writes). So the dampener's memory is still set at the push and a separate `awaitingOwnFp` excuses a
  foreign slot until the push is seen or `WRITE_SETTLE_MS` passes; a mutation check showed the six new tests fail without it.
- *Smaller:* a busy robot read as „wird übertragen" (own `busy` reason now); a clear refused while busy was forgotten (the node
  remembers it); a hung HF download/list blocked every token change (bounded); `verifyHfToken` never refreshed `auth.hfUsername`;
  the offline escape showed „wird geladen" for ever; the token field invited password managers on shared profiles.

**Proof and what is still open.** Assertions 043 / 044 / 045: 12 / 16 / 12 PASS on the scratch database, again after rolling all
three back (042's assertions: 19 PASS, i.e. the rollbacks restore 042 exactly) and re-applying twice. Not run on a real
`supabase start` stack or against the live project; nothing here was run on a rig, a real WebView2 or with real fine-grained tokens.

### Unreleased, 2026-10-03 (later) — closing the student window clears the robot's token

**Why.** „Abmelden" clears the robot's token slot (`signOutStudent` → `clearRobotHfToken`), but a student who just closes the
window never signs out, so the next person at the PC started on the previous student's token until their own login replaced it.
The Windows GUI is the one party that SEES the window end (the `webview_window` watcher thread), so it now asks the robot to
clear the slot. Windows GUI only: no change to the server package, compose, images, React, cloud API or the Pi agent.

**Mechanism: three options, one chosen.**
- (a) `docker exec … rm -f $HF_TOKEN_PATH` — rejected. The Dockerfile's `HF_TOKEN_PATH` gate proves `get_token()` re-reads the file on every call
  and returns None right after deletion, so a running `upload_large_folder` retries its failing call until the F7 stall watchdog
  (`UPLOAD_STALL_S`) kills the child and the student's upload ends „Failed". It also skips `_hf_token_lock`,
  `DataManager.invalidate_hf_namespace_cache()` (the class-level cache would keep the previous namespaces) and the immediate state publish.
- (b) the node's own service — chosen. `_apply_hf_token_request` succeeds for empty + nothing stored, REFUSES with the file untouched
  while `on_recording` or `hf_api_worker.is_busy()`, and otherwise clears, invalidates and publishes. The GUI calls `/register_hf_user`
  with an empty token from `docker_manager._HF_CLEAR_SCRIPT`, a fixed script run through `wsl_bridge.run` (the repo's carrier for
  multi-line WSL scripts; nested quotes through `wsl.exe` argv are the failure `_docker_cmd` documents), after a read-only `test -s` of
  the slot so the ordinary case (the student signed out first) starts no ROS process. The shape follows `entrypoint_omx.sh::disable_torque`
  (`timeout N ros2 service call`) and the `pas()` helper of `docs/COLLISION_ESTOP_WINDOWS_VALIDATION.md` (the two `source` lines).
- (c) "remove the file when the node does not answer" — rejected: a hung node can still own an upload child.

**Deliberate versus not.** Only an end that `destroy_all` did NOT cause is reported. Every `destroy_all` caller (`_on_close`,
`_stop_environment._do_stop`, `_run_prerequisite_checks_body`, `_scan_arms._do_scan`, and `_launch_installer_and_exit`'s tuple) is
followed by a container stop or a process exit, which already drops the tmpfs; a clear there would only race `compose down`. The
mark is per Popen (`_edubotics_deliberate`, set under `_lock` before WM_CLOSE or terminate), because the global `_deliberate_stop` is
cleared by the NEXT spawn: a watcher that wakes late and read it would classify the wrong spawn. The global stays for the legacy
`_runtime_missing` branch and tests pin it. The watcher now receives the Popen and the generation captured under `_lock`
(`args=(_process,)` read the global after the lock, which a racing `destroy_all` had already set to None).

**Race analysis.** Every new student session (a spawn, a refused spawn, `_webview_fallback`; not the live-child short-circuit) bumps
`webview_window._generation`, and the retry loop asks `is_current_generation` after each sleep, again once the single-flight lock is
held, and so right before the attempt. Ordering therefore holds by construction except for one case: an attempt that started BEFORE
student B's window opened may still be in flight when B's token lands. B needs window boot plus a typed login (`bootScrub` removed A's
session), the attempt is hard-bounded (8 + 1 s in the container, 15 s outside), and it self-heals anyway: `decideSync` with the slot
absent and the account `stored` returns PUSH (`present` false skips `taken_over`; the breaker needs three writes within 60 s).
Reopening already costs a re-login, so the clear adds no step the student sees.

**Outcomes and the one line.** `cleared`, `empty` and `no_container` end silently (the ordinary path logs nothing). `refused` and
`unreachable` retry after 15, 45, 120 and 300 s (five attempts, about 8.5 min; a window closed mid-recording is where a refusal is
normal, and the file is never forced). Only an exhausted budget with the window still current logs ONE line: `HF_CLEAR_REFUSED_DE`
(`[INFO]`, the token stays because a recording or transfer runs) or `HF_CLEAR_UNREACHABLE_DE` (`[WARNUNG]`). Decisions taken with the
owner: retry on refusal yes, no `rm -f` fallback, no success line, no node-side watchdog now.

**Evidence.** `tests/test_gui_robot_token_clear.py` (77 tests): the watcher with a blocking fake child (rc 0 reports once with
the spawn's generation; `destroy_all` never reports, also when the child is released after the next spawn cleared the global
flag; rc 3 reports AND flags the runtime; a raising hook ends the watcher without an uncaught thread exception); the generation
bumps; a blocking hook does not hold up `open_student_window`, `has_live_window` or `destroy_all`; the script is fixed, has no
`rm`, `unlink`, `tee`, `/run/edubotics-hf` or redirect to a file, and its service and type equal `robotChannel.js`; the sentinel
mapping for all five outcomes and every failure shape; the script EXECUTED under a real `bash` against stub `docker`, `ros2`,
`timeout` and `nice`, including the exact `ros2` argv `service call /register_hf_user physical_ai_interfaces/srv/SetHFUser
{token: ""}`; the retry loop with injected attempt, sleep and `is_current` (one attempt on `cleared`, none when superseded, a
silent stop between attempts, five attempts and the delays on a refusal, one line, no overlap of two threads); the `gui_app`
wiring on the AST and on the shipped method source; and a subprocess import with `tkinter`, `webview` and `clr` blocked. 19
hand-made mutants (no deliberate check, the global flag instead of the per-Popen mark, no bump at a spawn or at the fallback, a
bump at the short-circuit, a late generation read, the check after the sleep or inside the lock removed, no single-flight lock,
a log line for a superseded window, `check=True`, three delays instead of four, a non-empty token in the script, `refused`
mapped to `cleared`, an unbounded CLI, a hook exception escaping the watcher, the hook not registered, an always-current
predicate) were run against the suite: 17 were killed at once and the other two (a late generation read, an escaping hook
exception) got a test and are killed too. Setup suite: 1948 → 2025 tests, the same 5 `test_gui_theme` errors without tkinter (0
with a stub), skipped 81 → 81.

**Not run (no Windows, WSL or ROS here).** `wsl -d EduBotics -- bash` with the script on stdin and a nested `docker exec`; Jazzy's
real `ros2 service call` output and `timeout`/`nice` in the image; an X-click producing exit code 0 and `proc.wait()` returning at
once; the cost of the `ros2` CLI (about 100 MB, one DDS participant) inside the 6 GB server container while it records or uploads
(rig check: close the window mid-recording, watch for „Signalaussetzer", frame loss, OOM). Residuals and the node-side watchdog
trigger: `docs/KNOWN-ISSUES.md`, „A token can outlive a closed window".

### Unreleased, 2026-10-03 — Per-student Hugging Face token: entered once on the Startseite, stored with the account

**Why.** The student's Hugging Face token was a property of the PC: one slot in `%LOCALAPPDATA%\EduBotics\.env` (GUI
„Schritt D"), one in the Pi's `/etc/edubotics/.env` (System tab), forwarded to the robot as `HF_TOKEN`. On a PC shared by many
students everyone recorded under whatever the last person typed (the P0-3/P0-4 attribution defect in
`docs/KNOWN-ISSUES.md`), and the machine stamp, `hf_token_is_foreign` and `EDUBOTICS_HF_TOKEN_ANY_MACHINE` were three layers of
bookkeeping around that one wrong ownership. The owner wanted the token to belong to the ACCOUNT: pasted once on the Startseite
after the mandatory cloud login, delivered to any robot the student sits at, gone when they leave. The platform token
(`HF_TOKEN` on Railway + the Modal secret) and the classroom Jetson's read-only token are unchanged; cloud and Modal do not use
the student token this round.

**Cloud (migration 042, `cloud_training_api`).**
- `public.user_hf_credentials` (service-role-only: RLS on, no policies, every grant to anon/authenticated revoked, not in
  Realtime) holds `token_ciphertext` (CHECK: only a `v1.<kid>.<base64url>` envelope can be stored), `token_fp`, `token_hint`,
  the proven `hf_username`, `token_role` (CHECK: never `read`). The one writer is `store_user_hf_credential`
  (SECURITY DEFINER, `FOR UPDATE` on the `users` row like `register_dataset_safe`): it upserts the credential AND sets
  `users.hf_username` to the proven name in one transaction. Hand-run assertions: 19 PASS, rollback, re-apply, 19 PASS again,
  on a scratch PostgreSQL 16 with a non-superuser owner and Supabase-like default privileges.
- `services/hf_credentials.py`: AES-256-GCM, envelope `v1.<kid>.<b64url(nonce‖ct‖tag)>`, key `EDUBOTICS_HF_TOKEN_KEY` (+ optional
  `…_PREVIOUS` for rotation), AAD = user id; a fingerprint `sha256("edubotics-hf-token-fp:"+token)[:16]`; the shape rule is
  `fullmatch` (a `$`-anchored `re.match` accepts a trailing newline). `cryptography` is imported lazily.
- `routes/hf_token.py`: `GET` status, `PUT` (shape → `HfApi(token).whoami()` → name checks → read-only refused → encrypt → RPC),
  `DELETE`, `POST /reveal` (the plaintext only ever leaves here, to its owner), `POST /verify` (re-asks the Hub and re-encrypts
  under the current key). Token-semantics errors are 422, never 401/403 (the SPA signs out on those from `/me`). The request
  body is an untyped `Body(default=None)` read by hand, so FastAPI's default 422 cannot echo a token (the first version used a typed model and still echoed a non-object body; fixed in the final verification round); `verify` stands down with 409 when the stored fingerprint changed during its Hub call; nothing logs a token, fingerprint or
  ciphertext. `PATCH /me` answers 409 once a credential exists; `POST /me/delete` removes the caller's stored token best effort
  (owner decision) and names that in its message only when it happened.
- `main.py`: boot probe 15/11/21, a malformed key refuses to boot while an absent one only warns, method-pinned per-user rate
  rules, a `PUT` body-size limit. `cryptography==49.0.0` pinned (a cp311 manylinux wheel was verified to resolve); the one
  `ci.yml` edit this needs is NOT in the commits (the pushing GitHub App may not touch workflow files): the owner adds
  `cryptography` to the `python-tests` pip install line when merging, otherwise the cloud tests that exercise the
  AES-GCM envelope error out on the runner.

**Robot (`physical_ai_server`).**
- `/register_hf_user` no longer runs `huggingface-cli login` (token in argv, token files in the persisted `huggingface_cache`
  volume). `_apply_hf_token_request` sets, replaces or clears ONE file at `$HF_TOKEN_PATH` (compose: `/run/edubotics-hf/token`, a
  private 1 MB tmpfs on `physical_ai_server` only) through the stdlib-only `hf_token_store.py` (atomic, 0600). `huggingface_hub`
  re-reads that file on every call and the spawned upload child inherits the variable, so no consumer changed. A change is refused
  while recording or while the HF worker is busy; the same token again is a no-op success; `user_id_list` is always empty.
- `/edubotics/hf_token_state` (latched + 1 Hz, own callback group, published even when `accepts` is false) carries a fingerprint
  and three booleans, never the token; the legacy `token`/`stored_tokens` files are purged at boot.
- `hf_…` is scrubbed from the HF/HTTP loggers and every handler: installed at node import, again after `HfApiWorker` ran
  `basicConfig`, and inside `hf_api_worker._worker_process_loop`, because that spawned child never imports the node (the spec's
  logger-level-only scrubber missed it, and missed child loggers, tracebacks and exception arguments — fixed here).
- The thin Dockerfile gate pins the three facts the design rests on (the constant honours the env var, a rewritten file is seen
  at once, a deleted file means no token) plus „nothing disables the implicit token", for amd64, Jetson and opi alike. Its Python
  starts in column 0: the first draft's two-space indent was an `IndentationError` at BUILD time, found by the audit, now
  compiled out of the Dockerfile text by `tests/test_hf_token_compose.py` (with negative controls). The gate script was also run
  against a real `huggingface_hub` 1.33.0.
- Compose: `HF_TOKEN=${HF_TOKEN:-}` is gone from the student and opi composes (an environment token outranks the file). The Jetson
  compose is untouched, so its image reports `accepts:false`.

**SPA (Stream B, summarised from the contract).** A reconcile loop, not a push-once: `decideSync` compares the cloud fingerprint
with the robot's on login, rosbridge connect and focus and answers `push | clear | noop | wait | taken_over`; the plaintext lives
in browser memory only (plain thunks, never `createAsyncThunk`); sign-out clears the robot (bounded, errors swallowed); the
Aufnahme start is blocked only on a POSITIVE „no token / transfer pending / failed / taken over" answer. Audit S1 closed the one
real hole in the first design: the Benutzer-ID list was reloaded from whatever token the robot still held, so the previous
student's list could load for the next one; the gate now sits at the single choke point `useHfUserList.reload`.

**Removed.** The `.env` token and `HF_TOKEN_MACHINE`, `config_generator.write_hf_token` / `bind_hf_token_to_this_machine` /
`hf_token_is_foreign` / `EDUBOTICS_HF_TOKEN_ANY_MACHINE`, the GUI's Schritt D, the Pi's `handle_hf_token` + `POST /hf-token` +
`/status.hf_token_saved` + the System tab's token step, `DataManager.register_huggingface_token`, the SPA's unverified
`hf_username` auto-link (`useMeProfile`) and `registerHFUser` (which `console.log`ged the token and had no caller).

**Corrections to the plan (the spec's A.1/A.2 and the audit).** `fp` is 16 hex characters, not 8; `get_token()` reads the
environment per call, not at import, but `HF_TOKEN_PATH` itself is an import-time constant (compose sets it, so fine); the new
publisher cannot live in `_init_ros_publisher` (`test_signal_status_node_wiring` execs it with a fixed namespace) and sits between
`_init_ros_publisher` and `_init_ros_service` in its own method; the slice count is ten answering `signedOut` and two exempt
(`ros`, `jetson`), not nine; the GUI's Protokoll line must not use an en dash (`test_gui_log_levels`); `HF_TOKEN_BUSY_DE` names
transfers, not only uploads (`is_busy()` is true for downloads and list fetches too); two students on one Pi flipped the slot
forever in a simulation, hence the `taken_over` dampener and, after the audit's randomized run reached 59 writes, a circuit
breaker. A stale `.token.tmp` could outlive a clear (SIGKILL between fsync and replace): `clear()` now removes it.

**Not done, on purpose.** Cloud/Modal using the student token (private-dataset registration and training still answer „Worker hat
keinen Zugriff"); an organisation/school namespace model; a teacher „Token hinterlegt" view; authenticating rosbridge; the
`unverified` start block (the owner kept „unknown never blocks"); and migration 043 for the pre-existing direct PostgREST UPDATE
hole on `public.users` — documented with the exact proposal in `docs/KNOWN-ISSUES.md`, unconfirmed on the live database.

**Verification and what still needs a rig.** Run here: the SQL assertions (19 PASS, twice), the cloud suite (382 → 463), the
deps-free suite (1921 → 1945 tests, only the 6 baseline `test_gui_theme.py` tkinter errors), the Pi (594) and Jetson (30) suites, the
`physical_ai_server` pytest run (2751 passed, 6 skipped, against a baseline of 2658; the only 2 failures are the known Python-3.11-only ones, `test_stub_compiles_under_the_runner_python_floor` and `test_vars_is_validated_from_its_row_and_skips_unshowable_entries`), `docker compose config` on
the student, opi, twin and Jetson composes, the Dockerfile gate against a real `huggingface_hub`, the pinned gitleaks, and the
router under real FastAPI/pydantic. NOT run: a real `docker build`, a Docker daemon, a real Supabase project, a live Hugging Face
token (the real `whoami` role values), rclpy (TRANSIENT_LOCAL delivery through rosbridge, a real node respawn), and the
two-account end-to-end on a rig (read-token rejection, push latency, upload lands in the right namespace, a restart returns the
token, sign-out clears it, B never uploads under A, nothing with `hf_` in `docker inspect` / robot logs / the browser console /
Railway logs). Golden order for the release: set `EDUBOTICS_HF_TOKEN_KEY` on Railway → migration 042 → cloud API → web → images →
installer; rollback is the previous release plus `rollback/20261003120000_042_user_hf_credentials_rollback.sql`, cloud API first.

### Unreleased, 2026-10-02 (later) — Aufnahme 2.0 round 7: sentences that stay true, and a card that agrees with its rows

A fresh verification of round 6 (scratch `fresh1/`, `fresh2/` with screenshots) found no broken
recording, but texts and cards that could say something false. The owner's decisions are in
`plan.md`; the invariants in `CLAUDE.md`, the accepted residuals in `docs/KNOWN-ISSUES.md`.

**Texts under the shared cap.** Round 6 made one re-record cap of 2 per episode for gaps and
frame loss together, but the two end sentences still assumed one kind: after gap + gap + frame
loss, `FRAME_LOSS_END_DE` said the episode had lost frames „dreimal", and after frame loss twice
and then a gap, `GAP_KEPT_DE` said the source had failed „wieder". Both now say what is true after
any mix („… konnte auch nach zwei Wiederholungen nicht ohne Bildverlust gespeichert werden …",
„… nicht ohne Signal- oder Bildverlust aufgenommen werden und wurde trotzdem gespeichert …"); the
lost-slot warning says „1 von 301 Bildern fehlt" in the singular. Every remaining record sentence
of `data_manager.py` now comes from `record_texts_de.py` (the missing-video warning names the
camera in German instead of a Python list); the inference stale-camera sentence stays HEAD's (F3).

**The queued end, answered honestly.** A FINISH queued behind an ordinary record step — about
half of all presses — answered „wird beendet, sobald die verworfene Episode aufgeräumt ist"
although nothing was being discarded; now that sentence comes only while a discard is really in
flight (`DataManager.discard_in_flight()`). The source-dead end is documented against the owner's
bound: ≤ 3.5 s from the source's last message (2 s silence + the ~1 s official discard).

**The page.** After a collision in the save window of the LAST episode the robot counts the
episode and finishes; the finish card still added „Die Aufnahme wurde nach der Kollision beendet."
and the stage card behind the CollisionModal said „Episode N wurde verworfen" beside a row that
said „Gespeichert". The row now carries `inCollision`, the stage card says „Episode N wurde vor der
Kollision gespeichert …", and the counted last episode clears `collisionOpen`. A failed upload
showed step 3 as still to come (now skipped); a short session without upload showed its reason
twice, in the banner and on the card (now once, as the card's note); with „Datensatz
unvollständig" every row still claimed „Gespeichert" (now „Gespeichert, Datensatz unvollständig");
the header pill said „Timeout" (now „Zeitüberschreitung"). One item needs a file outside the page's
own: the red registration-failed toast that repeats the card's hint (`KNOWN-ISSUES`).

**Documented, not fixed (owner).** „Verwerfen und beenden" within ~1 s after „Wiederholen" keeps
the retake (the RERECORD meets the running discard and answers busy, so the page sends no FINISH;
workaround: wait a moment or press „Beenden" again). A session switched to upload-off followed by a
Daten-tab upload can overwrite a private hub dataset of the same name (that upload path has no
existence check). Rig gate G3 gets its acceptance, timestamp jitter SD ≤ 4 ms, with the measured
table (≤ 4 ms ≈ 0, 5 ms 0.26 %, 6 ms 0.94 %, 7 ms 2.6 %, 8 ms ~5 % + 5 %), and the capture path its
stall bound (≤ 0.30 s loses nothing; 320 ms lost one slot in 7 of 50 takes, 340–500 ms in 70–85 %;
each loss counted and warned; action age 113 ms at 350 ms). Docs: the smoke test runs in the amd64
and opi images, not Jetson.

### Unreleased, 2026-10-02 — Aufnahme 2.0 round 6: „Beenden" is never refused, and an error stop tells the truth about the dataset

Two final verifiers ran the round-5 build (verifier 1: the capture harness, the e-stop and the
smoke under load; verifier 2: the page through every new state at 1440/1366/1093 px) and found
what the owner then decided (`plan.md`, „Round-6 owner answers"). The invariants are in
`CLAUDE.md` (Rule §2's recording-side guards, the collision e-stop, „One recorder lock", „A dataset
is never overwritten", the Aufnahme page); the open gates in `docs/KNOWN-ISSUES.md`.

**F1 — „Verwerfen und beenden" could keep recording.** „Wiederholen" starts the official ~1 s
discard, which holds the recorder lock; the FINISH that „Verwerfen und beenden" sends a moment
later found the lock taken and answered „beschäftigt", and the page — correctly, for a busy
RERECORD — left the session running. The owner chose to queue the end on the server for every
client: `DataManager.request_end('finish'|'stop')` never waits, it is applied at once or the moment
the holder releases the lock (after a pending collision discard; Q3/Q4 judged when applied), and
`/task/command` answers success, with `FINISH_QUEUED_DE` on a record session when it was queued.
Measured: 0 of 24 direct and 0 of 12 old-client FINISHes busy, 20 page runs each ending with
exactly one episode; the smoke test gained `queued_finish_during_discard` with the real writer.

**F2 — the collision path shared the command queue.** With detection on the sensor thread
(C1-A), the trip still had to be PERFORMED on the default group, behind any queued `/task/command`
— the O4 trigger was met in verification. Both owner options were taken: the remaining record
commands wait at most `COMMAND_LOCK_TIMEOUT_S` = 0.05 s (was 0.25 s), and the trip hand-over and
the 5 Hz watchdog run in their own `_collision_cb_group`; because the watchdog no longer shares a
group with the resync completion, both now publish the flag under `_collision_flag_lock`, so a
watchdog True can never land after the resync's False. E-stop with four commands queued:
148–154 ms.

**F3 — a red cross beside „gesichert".** The D5 error stop finalized and then cleared the crash
marker whatever the finalize said, and the page drew the error-stop card with step 1 failed while
the sentence under it said the episodes were safe. Now the marker is cleared only by a successful
finalize, a failed one ends with `ERROR_STOP_INCOMPLETE_DE`, and the page reads the robot's
sentence: ✓ and „Auf diesem Rechner gespeichert" when safe, „Datensatz unvollständig" when not,
nothing claimed when nothing was saved. The verifiers' disk-fill case now ends through the 1 GB
floor with a successful finalize instead of an error stop.

**F4 — a bad token refused every recording.** D7's logged-in hub check refused the start on any
failure, so a school whose stored token had expired could not record at all, and a black-holed
hub held START for as long as the network stack waited. Now the check runs in a thread joined
after `HUB_CHECK_TIMEOUT_S` (15 s), a missing token or one the hub refuses at `whoami()` starts the
session WITHOUT upload (nothing can be overwritten) with a German notice the page turns into „Hochladen ist
für diese Aufnahme aus …" and a local finish naming the reason, a refused repo query names the
token („… oder schalte unter „Erweitert" das Hochladen aus"), and only an unreachable hub still
refuses with `HUB_CHECK_REFUSED_DE`.

**Corrections.** C5: a camera at the full rate whose stamps jitter ~6–7 ms with a slow drift
produced up to 10 repeat/skip PAIRS per 300-frame take (verifier 1), and the per-take warning read
them as „zu wenige Bilder"; `TakeIntegrity.excess_repeats` now nets the skips first (7 ms stamp
jitter at 30.02 Hz, 10 seeds: the round-5 rule fired on 3, the round-6 rule on none). One shared
re-record cap, `MAX_REDOS_PER_EPISODE` (2), for gaps and frame loss together, so a C7 end is
reachable after any mix. A gap in the take „Beenden" ended is „Signalaussetzer, verworfen", not
„Bildverlust". The upload-stall card said „später im Tab Daten hochladen" twice. The data
manager's inline sentences of these paths moved into `record_texts_de.py` (the rest followed in
round 7; the inference stale-camera sentence stays HEAD's by design, F3). Docs: the D5-vs-stopped-source
wording, the honest-rate claims qualified by „stamp jitter ≲ 2 ms (G3)", the private LeRobot name
(`dataset_tools._copy_and_reindex_videos`, not our `_force_recorder_vcodec`), and HEAD's repeat
range (10–24 %, not 15–24 %).

### Unreleased, 2026-10-01 — Aufnahme 2.0 round 5: every frame decided from timestamps, and the recorder off the GIL's critical path

The Docker end-to-end run after round 4 (119 PASS / 10 FAIL / 2 SKIP) showed what the earlier
rounds had not reached: the datasets themselves were unclean. A 10 s take at 30 fps kept 350–451
of its 600 frames, 10–24 % of the kept frames repeated the previous image, 40–97 % skipped one,
and the take's real length drifted 2.8–4.3 s from what its `frame_index / fps` timestamps claim.
The owner asked for the most reliable fix (R5-1) and a dedicated capture architect designed it
(`docs/plans/2026-09-29-cyclo-parity/spec-r5-capture.md`, folded into `spec-r5-final.md`). The
invariants are in `CLAUDE.md` („Recording FSM", „Callback-group rule", Rule §2's recording-side
guards, the teleop collision e-stop, `/edubotics/signal_status`, „HF uploads", the Aufnahme page);
the open rig gates G1–G5 and A-R6/A-R7 are in `docs/KNOWN-ISSUES.md`.

**Two causes, compounding.** (1) The recorder sampled whatever was cached when its tick ran: a
tick landing just before a camera frame took the old one (a repeat) and the next took the one
after (a skip), the pair picker walked back up to 7 frames to find a „synced" pair, and a late
tick lost its slot entirely, so the timeline compressed. (2) The node's
`MultiThreadedExecutor` saturated the GIL: 2.23 ms of CPU per delivered message (cameras at
30 Hz, both arms at 100 Hz), the main thread 87–97 % idle waiting for it, so every record step and
the encoder thread waited too. Either half alone was measured insufficient: the executor alone
kept 15–43 % repeats; the sampler alone 2–7 % skips and up to 1.3 s timeline error.

**The sensor node.** Every camera, follower and leader subscription and the collision monitor's
three now live on a second node, `physical_ai_server_sensors`, spun by a `SingleThreadedExecutor`
on its own thread (0.18 ms per message). `use_global_arguments=False` is load-bearing: the launch's
`-r __node:=physical_ai_server` would otherwise rename it too (two nodes with one name, measured).
The thread is supervised (F3): every callback body is guarded, and three executor failures within
10 s end the process with `os._exit` so s6 respawns it (measured with an injected fault: three
failure lines, the FATAL line, pid 111 → 267, the next take clean); before, one exception killed
the thread silently while the main node kept answering — recording stalled and the collision
detector was deaf. `/edubotics/signal_status` gained one trailing key, `ingest`.

**The slot sampler.** Every source callback appends `(seq, arrival, t, msg)` to a ring, where
`t` is the header stamp mapped onto the server's monotonic clock (running minimum of
arrival − stamp over 2 s), so a late callback keeps its true time. Slot k is the instant
`t0 + k/fps`; the sampler decides it once, from history, when it is PROVABLY complete (a newer
sample of every source has arrived; streams arrive in order) or 0.1 s after its earliest
decision time. Per camera it tracks the frame phase relative to the grid with a second-order
predictor (the measured rate predicts the per-slot drift; without it a camera 1–1.5 % off the fps
produced up to 11 % excess repeat+skip, with it ≤ 0.07 %) and hysteresis (one honest repeat or
skip per drift cycle). `LOCK_TOL` 0.06 (not the capture spec's 0.02) locks a 26 Hz camera at
25 fps (excess 7.75 % → 0.23 %). The unstamped leader is back-dated inside a delivery burst
(action-age p99 70 → 15 ms under process stalls). A take now ends by frame count, not by wall
clock. Rejected, with evidence (spec-r5-capture §5): a fixed-deadline fresh wait + pair pick
(aliases up to 9.6 % at the bad phase, and a late tick still loses its slot), the literal closest
pair, a FIFO jitter buffer, master-camera clocking, arrival-only times (2.2 % vs 0.1 %), deeper
queues on the old executor, interpolation, LeRobot's own loop (3–12 % repeats, 5–20 % skips,
0.7–1.2 s error per 10 s), LeRobot 0.6.x (samples the same way).

**Measured on the full build, same host session** (real server, real LeRobot writer, a
time-coded mock, 2 × 10 s takes per cell; HEAD in brackets): independent 30/29.97 Hz cameras 600/600
frames, 0 % repeats, 0 % skips, 24 ms max timeline error (HEAD 367/600, 15.0 %, 78.5 %, 4321 ms);
5 ms jitter + 1 % spikes 600/600, 0.33/0.33 %, 26 ms (350/600, 24.1, 96.7, 4346 ms); 29.55 Hz at
30 fps 600/600, 1.42 % repeats (honest 1.5), 0 skips (451/600, 10.3, 41.8, 2815 ms); 25 Hz at 30 fps
600/600, 16.67 % repeats = honest, 0.08 % skips (363/600); 26 Hz at 25 fps 500/500, 4.30 % skips
(honest 3.85); a host with 2 CPUs and two busy loops 600/600, 0.08 %, 0 %, 41 ms (433/600, 23.1,
61.9, 2983 ms). Image-vs-state skew SD 5–14 ms, max action age 11–22 ms. The event model of the
final module (6 seeds × 60 s): indep 0.09/0.00 %, drift 0.20/0.19, stalls 0.08/0.00, compression
≤ 0.02 %, timeline error ≤ 67 ms.

**The recorder lock, and commands that never wait (O1, O6, F5, F9).** The record timer runs in its
own callback group, so one `DataManager` lock (`locked()` / `try_locked()`) serialises the record
tick, the commands and the collision path. A collision trip never waits for it (it only requests
the discard), and a record step that would run after a trip or into another session returns
without touching the DataManager (the session generation is re-checked after taking the lock: the
reviewer's c1a probe without that re-check let a straggler step skip a „Zurücksetzen" after a
resume). Every record command takes the lock for at most 0.25 s and otherwise answers „Die Aufnahme
ist gerade beschäftigt. Bitte versuch es gleich noch einmal." with nothing changed (measured: during
the ~1 s official cancel after „Wiederholen", three MOVE_TO_NEXT answered „beschäftigt" in
252–261 ms, all others in 2–9 ms). The page never answers a busy refusal with silence, and in
„Verwerfen und beenden" a busy RERECORD no longer falls through to FINISH — which would have KEPT
the take the student discarded. START sets its clock before the timer starts (with the recorder in
its own group the first tick could otherwise time out at once).

**The discard stays LeRobot's official one (O6).** Every discard goes through the public
`clear_episode_buffer()`; a private wake of the encoder threads was built and measured (~15 ms) and
rejected by the owner („no private LeRobot internals anywhere"). Its cost is the encoder threads'
1 s queue timeout: the take after a redo starts ~1.0 s later (`recordingAgainAfterMs 1014`, first
frames step 1, no hole).

**Collision detection moved to the sensor thread (C1-A, Rule §2, approved).** The pose and gpio
callbacks run on the sensor executor; a trip is latched (`_collision_trip_pending`, with a session
generation bump, under the publish lock) and handed to the main executor through a guard
condition, where `_on_trip_gc` performs the unchanged stop. The detector is serialised by its own
lock, and the 5 Hz watchdog does nothing while a trip is pending, so a stray False can never
follow a pending trip. E-stop latency 146–151 ms (HEAD 151 ms, same session). The detector, its
gating, thresholds, relax/home/resync and the round-4 resync ordering are unchanged; the
monitor's own callback group (O4) stays deferred, with its trigger in KNOWN-ISSUES.

**Session ends that keep what was saved (R5-2, O2, C6, C7, D5).** A required source silent for
2 s ends the session like „Beenden" with a German sentence naming it (the take in flight dropped,
saved episodes finalized and uploaded). A take during which a source was silent ≥ 0.25 s on its
OWN timeline is re-recorded („Signalaussetzer: …"), at most twice per episode, then kept with a
warning; an unstamped leader's gap counts only when the follower's delivery shows no pause in
the same interval (a server stall delays both). A frame lost in the encoder re-records the take,
detected through LeRobot's public warning „Encoder queue full for …" (owner Q2; the count is a
lower bound, detection exact: hevc 120 = 120, h264 1 vs 5), at most twice, then the session ends.
Every error stop now finalizes what was saved and clears the crash marker (D5), without uploading.

**Datasets that cannot be overwritten or silently stretched (D7, D4, O5/D6).** With „Hochladen" on,
the existence check asks the Hub logged in (`whoami()` + `repo_exists()`); any failure refuses the
start in German, because a fresh local dataset would later be uploaded with an orphan sweep over a
private Hub dataset the anonymous check had read as „absent" (measured: `requests.get` answers
401/404 for a private repo; a dead endpoint raises `httpx.ConnectError`). A resumed dataset must
pass LeRobot's own `sanity_check_dataset_robot_compatibility` (fps, features, robot type), each
mismatch a German sentence; before, a resume at another fps silently stretched or compressed the
episodes. The README is LeRobot's dataset card, rebuilt on every upload (repo_id included;
`license: apache-2.0` only for a public dataset), and our fork of the template is deleted.

**Uploads that cannot hang (F7) and say why they failed (R5-4b).** `upload_large_folder` retries a
failing LFS pre-upload or commit forever and its report line does not move during one large file,
so a dead network left the page at „Hochladen … 30 %". The child now forwards the library's
public ERROR lines; the parent ends an upload with no progress for 120 s while it logs errors, or
for 30 min at all, kills the child and says „Das Hochladen kommt nicht mehr voran …"; the local
dataset is untouched. Byte counters were measured useless (`/proc/<pid>/io` does not count
`send()`: 4 MB sent, 96 bytes counted; the NIC carries video and DDS; `hf_xet` uploads outside
httpx). Upload failures are classified by cause through the exception chain (auth / network /
busy / server) instead of guessing from the text.

**The page.** A collision in the save window settles on the first tick that counted it (the last
episode is counted while still saving: one „Gespeichert", not „Kollision" + „Gespeichert");
„Behalten und beenden" measures the run to the press; two new rows („Abgebrochen, verworfen",
„Signalaussetzer, wiederholt"); the Q8 reason survives a fast end; the local rosbridge reconnects
every ≤ 2 s without an attempt cap, so a stale RECORDING view after a link loss lasts ≤ ~4 s.

**Not changed, on purpose.** Inference keeps its observation rule (C3: the picker's walk-back can
hand the policy a pair up to 7 frames ≈ 233 ms old — documented); the fps default stays 30 with no
refusal for a slower camera (F2: its repeats are honest, the amber banner warns); camera exposure
waits for rig gate G4 (C4); LeRobot stays 0.5.1 (O3).

**What building the module found beyond the prototype.** Three of the capture prototype's choices
did not survive the pure tests, each fixed in `capture_timeline.py` and pinned there: (1) a camera's
rate was estimated from whatever had arrived when the slot was decided, and the 64-frame ring
shortened that window for a slot decided late, so a slot decided after a 300 ms stall could choose
a different frame than the same slot decided on time — the rate now comes from the sampler's own
per-camera series bounded by the slot time, and the stall test asserts identical camera and follower
choices; (2) the leader's period was the median interval of its last 40 samples, and a 300 ms stall
puts ~30 burst intervals of a few µs into that window, so the median collapsed and nothing was
back-dated (29 samples off) — burst intervals are now ignored; (3) a phase wrap could move a
camera's boundary back by a few ms and choose an OLDER frame than the previous slot's, a time
reversal in the dataset — a chosen frame is now never older than the last. The event-model
regression (the architect's scenarios, 2 seeds × 20 s, in `test_capture_timeline.py`) reproduces the
T4 numbers after these changes (indep 0.09/0.11 % repeats, cam25@30 17.02 %, stalls action-age p99
12 ms). Two spec test bounds were refined rather than met as written: the two-camera spread is
within one period + 3σ for 95 % of the frames, not always (the hysteresis band allows up to 1.5
periods while a drifting camera sits in it), and the worst-phase no-alias test uses 8 ms of DELIVERY
jitter (8 ms of capture-stamp jitter does alias).

### Unreleased, 2026-09-29/30 — Aufnahme 2.0: the recorder's ends made honest, and a new Aufnahme page

The owner asked for Cyclo parity on the Aufnahme tab (docs/plans/2026-09-29-cyclo-parity): a
timed-only page in the Startseite language with animated warm-up/reset, per-phase buttons and
keys, a problem banner that appears only for a real problem, and a finish flow. Building it
exposed how the recorder's FSM actually ended a session, and most of the work below is the
server being made to match what the page promises. The invariants are in `CLAUDE.md`
(„Recording FSM", the collision recovery, „The Aufnahme page"); rig gates A-R1…A-R5 are in
`docs/KNOWN-ISSUES.md`.

**Why FINISH needed rules at all (H1–H5).** At HEAD, FINISH or „Jetzt starten" during the first
warm-up crashed the recording: LeRobot 0.5.1's writer starts with an EMPTY buffer (not `None`),
`record_early_save` set `'save'`, and the next tick raised `ValueError(You must add one or
several frames …)` — reproduced with the real writer, which is why the CI smoke test exists.
FINISH never counted the partial episode (saved locally, never uploaded), STOP counted one too
many with nothing in progress, and FINISH during a frame drop re-routed to `'reset'`, so the
session simply continued. Each is fixed in `data_manager.py` and pinned by
`test_data_manager_record_fsm.py`; an empty buffer is now nothing to commit.

**Q3 / Q4 / Q8 — the RERECORD→FINISH window.** „Verwerfen und beenden" is two commands,
RERECORD then FINISH. Between them the server may already have started the next run (with
Zurücksetzen = 0 there is not even a RESETTING tick, H15), and FINISH would then save a
fragment the student had just asked to throw away. Rev. 1 of the spec answered with a 1-s
minimum reset; the second architect's probe E showed a 1.1-s run still saved when FINISH came
2.2 s later on a slow link, so a timer only moved the race. The owner chose a rule that does not
depend on timing: the server remembers a RERECORD received from the wire for
`RERECORD_FINISH_WINDOW_S` (5 s), and a FINISH drops any run that STARTED after it (Q4); a
FINISH also drops any run shorter than `EARLY_SAVE_MIN_S` (1 s, Q3 — it was never a real
attempt). The accepted edge: a student who presses „Wiederholen", starts again at once and then
chooses „Behalten und beenden" inside those 5 s loses that run. The owner kept the rule and
asked that the page say so (Q8): the client knows both times — its own RERECORD send and the
RECORDING phase anchor — so `recordCommands` shows „Diese Episode war zu kurz nach dem
Wiederholen und wird nicht gespeichert." exactly when the server will drop it.

**F7b — a collision never reopens a finishing session.** The collision path calls
`re_record()`, which used to rewind unconditionally. The second architect's probe B: FINISH
latched, then a collision → the session rewound to `'reset'` and never completed; the finish the
student had asked for silently turned into „keep recording". `re_record()` is now a no-op in
`finish`/`stop`: the collision still halts and discards nothing new, and the finish completes
(owner-approved change to a collision path).

**F1 — „Notentriegelung" ends the recording like FINISH.** `FORCE_RESUME_TELEOP` used to clear
the interrupted-recording marker, so completion published a bare READY: the DataManager was
never finalized, nothing was uploaded, the crash marker stayed, and a page tracking the session
would have reported „Das Hochladen hat nicht begonnen". Now `_end_interrupted_recording` calls
`end_session_now` (finalize + upload per the existing guards). The first version published only
the terminating READY, so a warning the finish raised (frame loss on save, a missing video file)
never reached the page; the verification round made it publish the record status (SAVING, with
that warning) first, as the record timer's last tick does.

**Q7 — a collision between commit and count.** `save()` commits an episode one tick before the
count; a collision in that window let `re_record()` clear the latch, leaving the episode on disk
and uploaded but uncounted (probe V19: `committed_on_disk=1, count=0`) — the session then
recorded one episode more than asked, and the page showed „Kollision, verworfen" for an
episode that was kept. The owner chose to count first, exactly like the save-completion branch,
and then rewind; the contact happened after the episode's frames ended (SAVING records nothing).
On the LAST episode a rewind was first assumed to start a run with no room; measured, a literal
rewind adds no frame, but it publishes a phantom RESETTING („Episode N+1 von N") for the whole
Zurücksetzen time and a RECORDING tick before READY — so that case goes to `finish` instead.

**What the verification round found on top.** A STOP during a latched save stopped counting the
committed episode (HEAD counted it; the owner: count it). A session ending before any dataset
existed left its crash marker. And, pre-existing since before this work and found only by
mutation-checking the smoke test: `_episode_reset` tested the writer by truthiness, but
`LeRobotDataset.__len__` is the number of SAVED frames, so in the first episode of every new
dataset „Wiederholen", a collision discard, the frame-drop re-record and a dropped FINISH run left
their frames in the buffer and the next saved episode carried them (real writer: 30 discarded +
40 new = 70 frames saved). Now `is not None`, and the smoke test has a „Wiederholen in the first
episode" scenario that fails against the old test. The second verification round's recorder find: after a discard the next take's first frame
waited ~0.9 s — the DataManager only dropped the buffer, so LeRobot's `start_episode()`
cancelled the stale streaming encoder lazily on that frame, and the cancel waits for the encoder
threads' 1 s queue timeout. The owner chose LeRobot's official way over a private stop sentinel:
`discard_episode()` calls the public `clear_episode_buffer()` in the next, frameless record tick
(at the start of Zurücksetzen; `scripts/lerobot_record.py` clears after its reset loop, right
before the next take), and the smoke test fences where the cancel lands. A deeper review then
showed the ~1 s still blinds the collision detector — the record timer and every collision
callback share the node's default callback group, exactly as main's lazy cancel did at the next
take's first frame — so round 4 runs the pending cancel or the F1 finalize in
`_on_resync_complete` before `/collision_flag=False`, arm still frozen, and leaves a separate
callback group for the monitor (which needs a DataManager lock) to a later round. On the page: at 1093×550 the problem banner
slid under the sticky action bar and the finish card lost its top (banner and bar are now one
sticky footer; cards centre with auto margins; the narrow finish card joins the flow); a mouse
click left the focus on a stepper or switch, so Space pressed it again instead of starting (the
page's buttons now give the focus back after a pointer click — and, found in the second
verification round, so do the sidebar and bottom-navigation buttons: a student arriving by a
click on „Aufnahme" had that nav button focused, and Space pressed it again instead of starting); the page re-rendered ~60 times a
second because the shell subscribed to the whole `taskStatus`/`taskInfo` (memoised page, a
narrowed shell, reference-stable selectors and reducer; measured afterwards ~4/s while
recording and ~2.4/s idle, i.e. a few times a second, never per tick); and the action bar shed the dots' label
in every phase at 1440/1366 (it now measures and sheds only when three command buttons do not fit).

### Unreleased, 2026-09-28 — Vormachen opens one window per kind, and the whole app draws one icon style

The owner asked for two things (docs/plans/2026-09-28-vormachen-einzeln):
a record button wherever a kind of thing is listed — Aufnahmen, Ziele,
Positionen, in Blöcke, Python and Java alike — opening a window that
records ONLY that kind; and every emoji used as an icon, anywhere in the
software, replaced by one good-looking icon set.

**Why the old per-kind buttons were not enough.** Buttons „✋ Bewegung/
Position/Ziel vormachen" already existed in the flyout, the code „+ Neu"
menu and the code drawer, but each opened the same mixed window: the
`focus` value only drew a two-second ring around one button, and every key
still worked — P during a Bewegung take stored a Position. Owner decisions
D1–D4 made the window the unit: „Bewegung vormachen" (Space, F, the
review), „Position vormachen" (P, F), „Ziel vormachen" (Z, F), several
items per window, the toolbar's „Vormachen" a chooser, and the mixed window
gone — accepting that a student can no longer mix kinds in one session or
press P/Z during a (leader) take.

**One predicate for keys and buttons.** `teachGates.teachKeyOffered` is the
contract, and it sits at the FRONT of `useTeachSession`'s `handlerFor`, the
single function both the keyboard and every button press go through — so a
key without its button is dead by construction, not by a second list that
could drift. The overlay ANDs every button cell with the same predicate and
renders only the offered buttons. `focus` was renamed `kind` end to end;
the slice and TeachHost drop a request without a valid kind, so there is no
kind-less window. The unreachable `aufnahme` rows for P and Z were deleted
(and `TEACH_ZIEL_BLOCKED_REC` with them). Mutation: removing the gate turns
12 engine tests red; the capture path's own re-check keeps the other P/Z
tests green, which is the defence in depth it is there for.

**One table of creation buttons.** `sammlung/newActions.js` now carries
every creation button (id, tab, label, icon, action, when offered) and is
read by the flyout, the drawer — which offers its „Neu" row for Blockly
programs too now (D5) — and the code sidebar, whose Aufnahmen, Ziele and
Positionen rows gained their own kind-icon record button. D9 fixed a
disagreement on the way: the drawer offered „Ziel auf den Sim-Tisch setzen"
outside the simulator while the flyout did not; now the Sim-Tisch exists
only inside it and the camera pin only outside.

**Icons inside Blockly without subclassing Blockly at import.** Nine page
tests mock `blockly/core` with just `svgResize` and `Events`, and
WorkshopPage reaches the flyout code through toolboxCategories, so a
top-level `class … extends Blockly.ButtonFlyoutInflater` would have thrown
at import and taken every page test down. `IconButtonInflater` composes
instead: Blockly's own inflater (built lazily) makes a real `FlyoutButton`,
so callbacks, keyboard navigation, focus and touch stay Blockly's, and the
icon is added to its DOM afterwards (18 px wider, text shifted by 18 px,
the icon group painted explicitly so the button's `fill` cannot leak in).
It is held to the same six criteria as the asset cards in the real flyout.
The icons themselves never go through `react-dom/server`: a react-icons
component returns an element whose `props` already hold the icon's shapes,
so `icons/svg.js` reads them off it.

**Lucide everywhere.** One registry (`components/icons/registry.js`, the
only importer of `react-icons/lu`), four custom icons in Lucide's own rules
(robot arm, leader arm, gripper, a Python snake — to be approved by the
owner on sight), 36 files moved off Material/Tabler/Octicons, and every
remaining glyph in the app replaced — 164 inventory lines across 57 files
by the plan's count; a fresh espree scan found 140 string tokens in 47
files, all gone, plus one tutorial sentence and 26 Python strings. The
breakpoint Protokoll line lost its ⏸ on the server; the client draws the
pause icon for any line starting with `BREAKPOINT_LOG_PREFIX`, lockstep-
tested against both server f-strings. The Hugging Face toast was English
plus an emoji around the worker's German sentence on every upload; the
client now gets the sentence itself.

**Cost, measured.** What a page load fetches before it runs is the entry
chunk PLUS every chunk `index.html` modulepreloads, and this change added one
of those: rolldown now splits React into its own `jsx-runtime-*.js` chunk
(7,923 bytes raw; the lazy CodeEditor imports the icon helper too). Student
build, entry + jsx-runtime: 1,743,411 → 1,778,439 bytes raw (+35,028),
479,565 → 485,993 gzip -9 (+6,428); the entry alone grew +27,105 raw /
+3,403 gzip, which understated the cost. The other two preloaded chunks
(`chunk-*.js`, `blockly_compressed-*.js`) are unchanged. About 94 Lucide
trees in the bundle out of the set's 1,541 (tree-shaking works); no
`renderToString`/`renderToStaticMarkup` in any chunk.

**Fences.** `noIconGlyphs.test.js` (espree tokens, escapes and entities
decoded, JSON walked) and `test_no_icon_glyphs.py` (Python string
constants) each failed on a deliberately reinserted glyph — a ■ in
RunControls, a ▶ in the Sage tutorial, a ✓ in the GUI, a ⏸ in code_rpc —
and the import rule failed on a reinserted `react-icons/md` import.

**Deviations from the design, and why.** Debug is the bug icon (LuBug)
everywhere rather than a magnifying glass, since the button says „Debug";
„Alle verwalten …" stays a plain flyout button (it navigates, it creates
nothing); German was applied to the whole UI element whose glyph changed
(the merge section's headings and remove buttons), the rest of those boxes
stays English and is listed in KNOWN-ISSUES; `registerSammlungCategories`
also registers the icon inflater (idempotent) so its flyouts never emit a
type nobody inflates.

Not verified here: any of it in a real WebView2 at the three scalings, on a
rig, or by a screen reader — rig gate S-R13 and visual gate S-R14.

**Review round 1 (same day).** Two fresh reviewers found no blocker and no
major; the owner answered with four decisions (R1-O1: every remaining
non-Lucide icon too; R1-O2: finish the German of every component this change
touched; R1-O3: „Öffnen" and „Verlauf" behave like the new menus; R1-O4: no
further review round after the fix) and a fix list of twenty items.

- *A click into Blockly never closed a menu.* Reviewer A confirmed it:
  Blockly's gesture calls `stopPropagation()` and `preventDefault()` on the
  workspace's pointerdown, so the chooser's bubble-phase document listener
  never heard it, and the open menu stayed over the editor. One hook,
  `usePopoverDismiss`, now closes all four popovers (the chooser, „+ Neu",
  „Öffnen", „Verlauf") on a pointerdown heard in the CAPTURE phase and on
  focus leaving the component; Esc hands focus back. A test injects a real
  workspace and proves the premise (the bubble listener never fires) and the
  fix; moving the listener back to the bubble phase fails four tests. Holding
  Enter on the chooser no longer picks its first item (key repeat ignored).
- *The custom icons were two thirds the size of their neighbours*, and the
  leader arm differed from the follower only by a 3-unit circle. They were
  redrawn to fill the grid (a bounding-box test now requires ≥ 16 units on the
  longer axis; the old test grew arcs by their radius and so could not have
  measured this — it now samples each arc exactly); the leader arm ends in a
  closed handle grip. The unused gripper icon is gone, and a new test fails on
  any registry entry no source file references (search, arrowLeft, activity
  and clapperboard were unused too; `merge` gave way to `mergeData`, one icon
  per concept, and the „Abgebrochen"/„Fehlgeschlagen" icons are named
  `cancel`/`failed` by meaning).
- *Solid where the fill meant something*: Start, Pause, Schritt, Stopp and
  Weiter are filled in the ControlPanel, the run bar and Vormachen alike, and
  „Aufnahme läuft" shows the filled red dot again — decided once, in the
  registry (`SOLID_ICON_NAMES`), so the three surfaces cannot disagree.
- *Toasts in one style*: react-hot-toast's own animated check and cross were
  still drawn for every bare `toast.success`/`toast.error`; the Toaster's
  defaults are now the Lucide icons, and every toast icon takes the toast's
  own text colour (a red icon had vanished on the red error toast).
- *A future Blockly could have emptied a Sammlung category*: a throw in
  `decorateFlyoutButton` propagated out of the inflater. It now warns once and
  returns Blockly's plain button, and the decoration changes nothing until the
  icon is drawn. The icon also follows the button text's size, so the
  high-contrast theme's 16 pt buttons carry a 20 px icon, not 14 px.
- *Four defence-in-depth guards had no test of their own* (a mutation of each
  left every suite green): `capture()`'s kind check, `previewOnRobot`'s
  Bewegung check, the absence of P/Z in a take's row, and the kind AND in the
  overlay's button cells — each is now reached past the key gate and pinned.
- *The glyph fences had blind spots*: ⓘ, ⟳/⟲ and the Braille spinner's
  range were not banned, a glyph built by `String.fromCodePoint(…)` or
  Python's `chr(…)` was invisible, and the arm container's own scripts
  (whose `MSG_*` reach the Startseite) were not scanned. The widened ranges
  immediately found RightDock's ⟨/⟩ collapse glyphs. A new rule allows an
  inline `<svg>` only where a list says why (charts, illustrations, the
  brand mark, Blockly images); ControlPanel's liveness spinner turns a
  loader icon one step per status message instead of cycling Braille
  characters (never a free-running spin, which would claim a liveness
  nobody measured).
- *German*: the merge, Hugging Face, delete and file-browser tools, the
  instruction and tag inputs, the system gauges and the model lists are German
  throughout, fenced by `germanUi.test.js`; the node's Hugging Face control
  answers (busy, canceling, dispatched, failed) are German too, and an
  unexpected exception is logged instead of echoed.

Cost of the round (student build, entry + jsx-runtime, measured at the round's
last commit): 1,781,088 bytes raw / 487,434 gzip -9, +2,649 raw / +1,441 gzip
over the first round and +37,677 / +7,869 over the release before this
change; teacher-web entry 1,312,695 raw / 350,799 gzip (+299 / +350). Still
91 Lucide icons in the bundle and no `react-dom/server`.

**Final review (one fresh reviewer, owner's choice).** Ready for a PR, no
blocker or major; 27 mutation probes, all red. Its leftovers were fixed by the
conductor, each pinned by a test: a disabled ControlPanel button dims its icon
by opacity (a 35 %-alpha colour painted a solid icon's fill and stroke twice,
drawing a bright ring round a dimmed Stopp); the tutorial's „Vorheriger
Schritt" draws the chevron instead of a typed ←, which the glyph fence cannot
see because it allows ← → as key names; the empty camera cell shows the plus
icon and its close button, like the policy download's, has a German name; the
„Aufnahme gestartet!" toast shows the record symbol, not a plain white dot on
green; a spinner that only says „läuft" is the loader icon (a refresh BUTTON
may still turn its arrows while it reloads). The pre-existing clipping of
ControlPanel's „Wiederholen" at narrow widths is identical at the release and
unchanged here.

### Unreleased, 2026-09-28 (fix round 5) — the page acts on the program it holds, and the last values arrive

Two more fresh reviewers (5-A adversarial, 5-B regression and delivery)
read the branch after fix round 4. 5-B found no regression; 5-A found three
PRE-EXISTING ways one program's content reached another. The owner decided
to fix those three here for Blockly and code alike (R5-O1), to record the
Java refusal gap instead of fixing it (R5-O2), and to end with one final
fresh review (R5-O3). A fresh implementer reproduced every finding before
fixing it, and proved each protecting test by mutation in a scratch copy of
its commit: 74 mutations, every one red. Two first came back green (Java's
int wrap-around, a queued save's switch check); each got the test it lacked.

**A save while the next program loaded wrote the old one into it (MD2).**
The page targeted `selectedWorkflowId`, which moves the moment the student
picks a program, while the editor still held the previous one until the row
arrived. „Speichern" or Strg+S in that window wrote program A into B's row
(both notations; reproduced with the real toolbar), and after a load that
FAILED a save overwrote the row that failed to load. The page now keeps the
open document's identity itself (`openDocId` and a document token, written
through refs), refuses every save while a program loads or a version
restore is on its way, and a failed load holds no row, so a save creates
one. Found on the way (also pre-existing): a Blockly program that just
opened ran — on Start — and saved the PREVIOUS program's last canvas edit,
because the page's copy of the last edit and the store's copy outlived the
document; both are reset whenever a document is replaced, synchronously.

**A version restore that landed late replaced another program (MD3).** A
restore of A resolving after B was opened put A into B's editor, and the
next save wrote A (with its Ziele since 041) into B. A restore result is now
applied only while the document it was asked for is still open (its id and
token), no document switch starts while a restore is on its way, and the
history takes no restore while a save or a load is in flight.

**A switch during Start ran the old program (MD5).** Start awaits the
breakpoints and the recordings before the run is marked running, so the
switch lock was not yet up: A's run started while B was shown, and A's
highlights and values landed in B. RunControls now reports that window, the
page refuses every switch in it („Das Programm startet gerade – bitte kurz
warten."), and a start whose document changed anyway is not sent.

**The insertion validator (MD1, MD4, md1–md5, nd1).** The empty row after a
file's final line break was clamped onto the row above, so „Einfügen" there
put the line INTO a trailing `for` while Enter gives column 0; it is its own
row now. A blank row between a decorator and its `def` (a SyntaxError) and
between a `def` and its docstring (it demotes the docstring) are refused. A
`with suppress(…)` no longer swallows a quiet `return`, and a `try` whose
body leaves quietly, or through `sys.exit` its `except Exception` cannot
catch, no longer lets a dead line in. Java constants are evaluated in Java's
own arithmetic (integer division, int/long wrap-around, `?:`, the declared
type): JavaScript arithmetic judged `while (1 / 2 == 0)` completing, and
javac rejected the „reachable" line. An untyped lambda parameter shadowing
a constant field and a `continue` nested inside a `do … while` were wrongly
refused. A whitespace-only row shallower than the statement after it no
longer counts as a step back (Enter there gave an IndentationError), and
Tab on a blank row agrees with Enter. Four hunks no test protected (5-A
F3) got tests. The judge now also checks HOW OFTEN a marker runs (a line
inside a loop is not the line after it) and proves every „never runs" hint
by placing the line there anyway: 261 fixture cases (125 insertions, 136
hints), every insertion compiled and run by CPython 3.12.3 and javac
21.0.12 in the rebuilt runner image, and 74 editor cases.

**The last live values (md7).** The launcher unwired the hook, `final`
skipped the last values after one interval when another thread held the
stub's RPC lock, and `__exit` then waited for the same lock without a bound
anyway: a program with a worker thread ended showing stale values, and a
value a helper module kept never arrived. The last values and `__exit` now
go out under ONE hold of that lock, and come from every project module. In
the rebuilt image: a daemon thread looping robot calls — `wert=-1` arrives
(before: `wert=21`, stale), a helper module's `modulwert=99` (before: none),
a 3 s call in flight — `wert=5` (before: `wert=0`); the end after the
program's last statement was 3.01 s behind the 3 s call before and after,
and 0.4–1.4 s behind a looping worker where it was 2.8–22 s (four runs of
two programs each). The lock's unfairness stays (pre-existing, not changed).

**Smaller (md6, md8, nd2–nd6).** A code run's recording fetch asked for
names seen only in comments first, and sixteen of them crowded out the one
really played. Two server budget tests measured elapsed time after the
burst and failed under CPU load (1 of 10 runs, 36 busy processes on 18
CPUs) because the bucket refilled meanwhile; they count what is served now
(10 of 10 under the same load). Java `zeige`: a `toString()` throwing an
`AssertionError` reached the program; a map of a million entries was
rendered through its `toString()` first, and a 4-million-bit `BigInteger`
spent 0.7–1.5 s being converted to text before being cut — both bounded now,
and the comment claiming „never a wrong last digit" is corrected. The
Vormachen clipboard memory is forgotten at sign-out, a paste over a
selection is an ordinary paste, and a live-values dict with an unshowable
key says so instead of reading as `{}`.

**Deliberate test changes.** Page tests that modelled a student's edit as
store content present BEFORE the row arrived now make the edit after it
(that is what a canvas reports; the old shape passed only because the mock
store never answered the page). The round-4 tests that pinned „`final`
skips after one interval" pin the one hold instead, and the launcher's
`__exit` is looked for in `finish_run`. Two fixture expectations changed on
purpose (the explicit-too-shallow row now inserts; a line past a file's end
goes below its last row).

### Unreleased, 2026-09-28 (fix round 4) — an empty row is not a step back, a paste is what was copied

Two more fresh reviewers (4-A adversarial, 4-B regression and delivery) read
the branch after fix round 3. A fresh implementer fixed every finding; each
fix has a test that failed first, and each protecting test was proven by
mutation (its production hunk removed in a scratch copy of the commit: 37
mutations, every one red; one hunk no test could tell apart was taken out
instead). The owner decided two things (R4-O1, R4-O2) and
the conductor three. This entry supersedes the round-3 sentence „a
multi-line paste into a line's indentation keeps its relative shape at the
cursor's column".

**An empty row was read as column 0 (MC1).** Round 3's rule kept „the
student's own indentation" on a blank line when it was a level a statement
may take — and the empty string always is (the top level). So Enter on the
empty line between two statements of a function body wrote a line at
column 0: in `import robot / def main(): / robot.home() / (empty) /
robot.log(1) / main()`, Enter on the empty line and `robot.beep()` gave a
program CPython 3.12.13 refused with „IndentationError: unexpected indent",
where stock CodeMirror gives the body's four spaces. „Einfügen", a drop and
Vormachen refused the same spot with „Hier passt die Einrückung nicht zum
Block". Now an empty row (or a column-0 comment) takes the level the next
statement needs; only explicit, non-empty whitespace is a step back; at the
end of the file, with nothing after it, column 0 stays. The fixture cases
`dedented_blank_mid_block` and `before_else_clause` (the empty row before an
`else:`) turned from refusals into insertions; the clause and indentation
hints keep cases of their own with explicit whitespace.

**A paste is what was copied (R4-O1, mc1, mc2).** Round 3's paste filter
re-indented every multi-line paste onto an indented empty position, which
changed a pasted multi-line string's content and a snippet's structure. It
is gone. The one exception is the text Vormachen itself put on the
clipboard, remembered in memory: pasted as it is, it lands like „Einfügen"
— whole lines below the cursor line, checked by the same validator, or
nothing and the German reason. The clipboard text now ends with a line
break: following Vormachen's own „Strg+V" hint at a line's end used to give
`robot.home()robot.move_to(…)`.

**The validator's remaining holes (mc4, mc5, mc6).** A handler-less
`try`/`finally` around a body that never completes (the „clean up on stop"
pattern) let a dead line in; so did `if True: return`, a `match` whose
catch-all case and every case return, `while "x":`, `os.abort()` and Java's
`Runtime.getRuntime().halt(0)`. A `with suppress(…)` whose body raises was
wrongly treated as never completing, and a Java row holding a whole
one-line switch was refused. On the Java side a `return LAUF;` or `case
STUFE:` was read as a declaration, so an interface constant from another
file looked like a variable and javac rejected the „reachable" line as
unreachable (4-A's K21/K21c). Proving that fix found the same broken outcome
through a real declaration: a same-named PARAMETER of another method
(javac 21: „unreachable statement"). The constant lookup now reads only the
declaration whose scope holds the condition. The insertion fixture has 206
cases (100 insertions, 106 German hints; 165 before this round); every
insertion was compiled and run to its marker by CPython 3.12.3 and javac
21.0.12 in the rebuilt runner image, and the editor fixture's 48 typed
programs by CPython. 4-A's own 86 probes: 85 as the review expected; its Q14 (`try: while
True: … except KeyboardInterrupt: pass`) stays allowed and dead in the
runner, recorded in `docs/KNOWN-ISSUES.md`.

**The final live values could hold the program's end for half a minute
(mc3).** `LiveValues.final` bounded its waits for another thread's check and
for the server's floor, then called the stub, whose RPC lock it waited for
without a bound; that lock is not fair, and a thread looping robot calls
kept it. In the rebuilt image a looping worker held the end 107.6 s (0.51 s
now) and one 3 s call 2.8 s (0.51 s now). `final` takes the lock itself with
the time left of its one deadline and skips the send when it is not free.
The lock's unfairness itself is pre-existing and stays (the conductor's
decision); it still delays `__exit`.

**Java `zeige` (nc1, nc2).** A student's `toString()` or iterator that
threw — a `ConcurrentModificationException` included — reached the program
from `Robot.zeige`; it shows „<?>" now. A `Path` showed as nested „…"
lists, a huge `BigInteger`/`BigDecimal` as „Infinity", and a `long` past
2^53 went as an exact integer JavaScript then rounded without a sign; they
show as text, text, and a double (the Python stub's convention). In the
image, a Java program through the real launcher showed
`[VAR:pfad="/tmp/ordner/datei.txt"]`, `[VAR:dezimal="1E+400"]`,
`[VAR:boese="<?>"]`, `[VAR:lang=9007199254740992.0]` and ended normally.

**The page (MC2, mc7, mc8, mc9, mc10, nc5).** Nothing failed when Start
ignored its blocking reason (4-A's mutation R31); a RunControls test pins it.
While the program the student opened was still being fetched, Start could
run the OLD program's files and Ziele under the NEW id (pre-existing); Start
and the previews now say „Das Programm wird noch geladen – bitte kurz
warten.". Two overlapping version restores unlocked Start mid-restore; one
restore runs at a time. A `replay` keyword call split over two lines was
seen by the editor's scanner but not by the run's fetch, so the run failed
with „Unbekannte Aufnahme"; the fetch takes the scanner's names too. Two
hunks no test protected turned out load-bearing and got tests: the document
token bumped when a fetch STARTS (an insertion finishing in that window
wrote into a program about to disappear) and the cursor moved after an
insertion (without it a second „Einfügen" landed above the first).

**Found on the way.** A CRLF program gained one empty line at its end every
time the editor synced an outside change (the minimal-diff sync compared
LF lines with CRLF text and carried a stray `\r` in); the value is compared
as lines now.

**Historical note (nc6).** Commit 08cd983 of round 1 fails eslint on its own
(an `act()` wrapper, fixed by the next commit 2939e9f); history was not
rewritten.

### Unreleased, 2026-09-27 (fix round 3) — the student puts the line, the block keeps its indentation

Two more fresh reviewers (3-A adversarial, 3-B regression and delivery)
re-read the branch after fix round 2. The owner had every finding fixed by a
fresh implementer (R3-O1), pre-approved one CI line (R3-O2), deferred the
command help (R3-O3), and, while the round ran, replaced every automatic
insertion placement (R3-O4). Every fix got a test that failed first, and
every protecting test was proven by mutation: removing its production hunk
turns it red. This entry supersedes the „Insertion guessed" paragraph and
the „the unit is the FILE's own" rule of the entry below.

**Indentation was still guessed from the wrong lines (MB1).** Round 2's
`detectIndentUnit` counted every positive indent step, including bracket
continuations. A clean 2-space program with three aligned two-row list
literals (the shape CodeMirror's own `delimitedIndent` writes) detected a
FIVE-space unit, and Enter inside its `if` body produced a program CPython
3.12.13 refused with „IndentationError: unexpected indent (line 10)". Mixed
files flipped too: a 4-space snippet pasted into a 2-space file made Enter in
the old block „unexpected indent", and one hand-typed 2-space block in a
4-space file made Enter in the 4-space body „unindent does not match". Now
only the step from a block opener to its first statement votes, and Enter
does not ask the file at all inside an existing block: `newlineIndentAt`
answers the block's own sibling indentation, and a new block's first line
gets the unit of the block its opener sits in. Python's Enter, Tab,
Shift-Tab and Backspace are bound above the default keymap to the block
structure's levels, and a multi-line paste into a line's indentation keeps
its relative shape at the cursor's column. On a 64 KiB program the
indentation question behind one Enter takes about 2 ms and one typed
character about 3.5 ms in a real view, the unit's re-detection on every
change included (jsdom on an Apple M5 Pro, medians of 15).

**The student places the line (R3-O4).** Round 2 placed a line without a
cursor at the end of the body that runs last and moved a line at a bad
cursor to the nearest safe spot. The reviewers still found lines above
`import robot` (a NameError), lines put straight into a `match` or `switch`
body, lines after `sys.exit(main())`, `while not False:`, `while 1 == 1:`, an
if/else that returns on both sides or Java's `System.exit`, all compiled and
never run, and a no-cursor Java insertion after `while (LAUF)` with an
interface constant that javac rejected as unreachable. The owner decided the
app should stop guessing: a line goes ONLY directly below the cursor line or
the drop line, and nowhere without one. `insertionTargetAt` became a
validator that answers either „here, at this indentation" or a short German
reason; the no-cursor placer (`mainTarget`, the `__main__`/final-call
descent, the Java `main` search, `NO_MAIN_HINT`) was deleted, not kept dead.
Vormachen without a cursor puts its lines on the clipboard. The reachability
analysis stayed, as the validator, with the review's corrections: Python
folds literal conditions and knows exit calls and `break` out of the loop in
question; Java treats interface fields as final (JLS §9.3) and a condition
with one non-constant operand as non-constant (JLS §15.29), so `i <
args.length` completes normally. Every line regex is CRLF-safe, and
`new Foo<T>() {` is an anonymous class, not a bracket the hint blamed. The
fixture has 165 cases (77 insertions, 88 German hints); each insertion is
parsed and run to its marker by CPython 3.12 and compiled and run by javac
21, and a case may not be both.

**Tests that protected nothing (MB2).** Removing the production hunk left
these green: the `__vars` budget charge (the test counted decoded frames),
the page's version-restore refusal (asserted outside `act`), the „Neu"
refusal (never reached), the history's pre-cloud refusal (masked by disabled
buttons), `fit_vars` before a robot call, the Java class-closer hint for local
and anonymous classes, and a breakpoint fence round 2 had deleted. Each now
fails without its hunk. Across the round: 55 React mutations, 6 runner and
server mutations and 1 scanner mutation, all red; for four of them the tests
from before the fix, run against the same mutation, stayed green, which is
the finding (one was this round's own: `test_constant_pins` caught that the
new Java value width was fenced against the table but never pinned as a
literal).

**The rest.** The document-switch lock applied even when the robot link had
died, so a run state nothing could retire locked the student out of every
other program; it now needs a live link, like „Abmelden" (mb1). An insertion
waiting for its module landed in whatever document was open when it
arrived; it now checks the document it started in (mb9), and „Einfügen" is
disabled while one runs, because a double click inserted twice (nb4). A
restore racing a run start could leave the cloud row restored while the page
refused to show it; a restore on its way now holds off Start and every
preview (nb2). The old document's Ziele subscription could mark the next
document as changed (nb5). A commented call's keyword argument counted only
in first position (nb3). Java `zeige` showed „[J@15db9742" for a `long[]`
and „[Ljava.lang.String;@6d6f6e28" for a `String[]`; every array and
`Iterable` is now a JSON list, by reflection, under the Python stub's depth
and width bounds (nb6). `LiveValues.final` could wait up to 2 s for another
thread's check and then one more interval for the server's floor; both waits
now share one 0.5 s deadline (nb7). A hostile raw-socket `zeige` flood costs
about 2 ms of CPU per frame, close to half a core at the 200/s budget
(measured with client and server in one process), recorded in CLAUDE.md as
the surface's known ceiling (nb11). CI's `python-tests` sets
`EDUBOTICS_REQUIRE_JAVAC=1` (nb10). The „about +28 kB" entry-bundle claim
named no build conditions and was dropped (nb9), and CLAUDE.md's „hover
docs" for `robot_api.json` was false (there is no hover help on a command;
R3-O3 records that gap). The code-runner image was rebuilt for linux/arm64
from a clean archive of the committed tree: `javac -Xlint:all -Werror`,
SmokeMain and `selftest.py --build` pass, and in the image every array type
renders as a list and the debug-hook suite passes on CPython 3.12.3.

### Unreleased, 2026-09-27 (fix round 2) — live values ride the program's own robot calls, and the editor indents like the file

Two more fresh reviewers (2-A adversarial, 2-B regression and delivery)
re-read the branch after the first fix round; the owner decided four things
(R2-O1…R2-O4) and had every finding fixed, each with a test that failed
first. This entry supersedes the „sampled every 0.5 s" and „also the
editor's `indentUnit`" of the entry below.

**Live values almost never arrived (MA2).** The line sampler sent `__vars`
only when the RPC lock was free, and a stub call holds that lock for its
whole round trip: a program of 0.5 s robot calls sent **0** value frames in
4.07 s, and the final values were never sent at all. The owner chose option
B (R2-O1): the sampler goes back to the highlight alone (`__line`, and it
reads only `f_code`/`f_lineno`/`f_back` — nothing reads a variable from
another thread any more, which also retires the CPython-3.12 `locals()`
hazard by construction), and the program's OWN thread sends the
module-level values right before a public robot call (the stub's
`_Rpc.before_call` → `edubotics_debug.LiveValues`), at most every 0.5 s and
only when they changed, plus once before `__exit`. Any failure switches the
values off for the run and never raises. In the rebuilt linux/arm64 runner
image: eight `robot.wait(0.5)` calls deliver `punkte` 1…8 at 0.5 s spacing;
150 short calls deliver 9 frames in 4.1 s; a value set after the last call
arrives at the end; against the pre-branch server the values switch off
silently while the program and the highlight carry on.

**The renderer could still run student code (mi1).** Four constructed
cases: `t in (list, tuple, …)` and the key-type check call a METACLASS
`__eq__`; a class `__name__` that is a `str` subclass runs its `__format__`
through the f-string; a `str`-subclass `co_filename` runs `startswith` and
`__getitem__`. Now identity comparisons, `type(name) is str` and
`type(path) is str`: student-code calls in the review's probe went from
(1, 11) to (0, 0).

**The two halves' bounds disagreed (mi4, mi5).** The runner's 100-node
budget emitted about 197 nodes per value once the `'…'` markers counted, so
thirty values passed the server's 5000-node total and the server dropped the
whole frame while the runner believed it delivered; a breakpoint with twenty
`[[0]*6]*50` locals showed 0 of 20 (the base showed 20). Dict keys were not
charged at all: a 3.5 MB snapshot, and `fit_vars` re-measured the whole dict
per cut. Now `robot_api` holds both halves' bounds and DERIVES the server's
frame caps from them (15 030 nodes / 30 000 characters), the server trims the
largest values to „<zu groß>" instead of dropping a frame, keys are charged,
and `fit_vars`/`fit_shown_values` measure each value once.

**The editor's `indentUnit` of 4 broke every 2-space program (MA1).** Enter
after a `for` in a 2-space body put the caret at column 6 (an
IndentationError) and Backspace could not step back one level. R2-O2: the
unit is the FILE's own (`detectIndentUnit`, 4 for a file without one), held
in a CodeMirror `Compartment` and re-derived as the file changes; Enter now
lands at column 4 and Backspace at 2. The test drives the real commands in a
2-space, a 4-space and a tab body and hands everything it typed to CPython.

**Insertion guessed (mi2, mi3).** Across the review's cases the round-1
insertion produced 6 Python syntax errors and 2 lines that never ran, and in
Java 11 compile errors (code after a labelled loop, `throw`, `while (1 == 1)`,
`try { while (true) … }`, an if/else that returns on both sides, a one-line
`main` with a loop; a cursor on an import, a class line or inside call
arguments), one line in a nested class's `main` that never ran, and three
German hints for programs that had a `main`. Insertion now reads the
program's STRUCTURE — the statement on the cursor's line, the body that runs
last, javac's own „can complete normally" rule — and whatever it cannot place
safely is a German hint. Every case is a fixture that CPython parses and runs
and javac 21 compiles and runs to its marker line.

**The rest.** A document switch while a program runs is refused with
„Stoppe zuerst dein Programm." on every path that replaces the document
(R2-O3; 17 tests failed first), and opening a saved program from an unsaved
one now retires the old values (`openWorkflow`). `zeige` says once when it
drops names past 256 (mi6), and a name `zeige` showed is no longer flipped
back by the automatic values (ni3). An old runner against a new server no
longer asks „Meintest du robot.zeige?" for `robot.zeige`; it says the two
versions differ (mi8) — the other mixes are recorded in KNOWN-ISSUES
(measured: a new runner's Java `zeige` on the old server ends with the old
server's „Zeile 0 in : …"). The scanner reads keyword first arguments
(`replay(name="W")`) and a Unicode boundary before the receiver (ni1, ni2);
the stub's own names left the variable list; a CRLF file gets CRLF. The
asset lint, forced on every deferred keystroke because `assetSources` got a
new identity each render, is forced only when the names it judges by
changed. The insertion code left the entry bundle (ni4:
1754.25 kB → 1736.68 kB, below round 1's 1738.73 kB despite this round's new
code; the student build's entry chunk, uncompressed, from a local `vite
build` with placeholder env values). The SQL assertion headers say how to run them — the squashed baseline
needs its one guarded line on a fresh database — and that 040's file run
after 041 FAILs T4b as well as T8 (ni5, ni6; measured on a local stack).

### Unreleased, 2026-09-27 (review round) — the sampler ran student code, and the O3 fallback shipped

Two independent reviewers took the branch apart; the owner had every finding
fixed (R-O3), majors to nits, each with a test that failed first. This entry
supersedes the „VERDICT: SAFE, so the full variant shipped" of the entry
below.

**The O3 gate measured the wrong thing.** The probe proved that reading the
main thread's `frame.f_locals` from the sampler thread gives exact values, no
exception and no refcount creep. It never looked at the STUDENT's view of
`locals()`: on CPython 3.12 that cross-thread read re-syncs the frame's own
locals dict — the same dict `locals()` returns — so a student's
`for k in locals():` inside a function raised „dictionary changed size during
iteration" (reviewer A's repro; the conductor re-ran it: 0 errors without the
sampler, a RuntimeError with it). On the host's 3.14 (PEP 667, `locals()` is
a snapshot) the same test passes, which is why the gate's own runs looked
clean — the runner ships 3.12.3. Reviewer B found the second half: the
renderer called `repr()` on student objects every 0.5 s, so a `__repr__` with
a side effect ran — four `robot.home()` calls in B's probe — and a big
container's full `repr` cost +50–87 % runtime. The owner chose the agreed
fallback (R-O1): live values are module-level only, and the sampler never
runs student code — exact builtin types, a bounded walk, `<Klasse>` read
through `type`'s own descriptor for everything else. The reviewers' repros are
now tests (`SamplerNeverRunsStudentCode`, run under 3.12 in CI). The
breakpoint path kept its `repr` rendering: it runs on the student's own
stopped thread, and sharing the new renderer would have changed what a paused
student sees without being strictly simpler.

**The server bounds what a charged frame may cost.** Rule §2's first
condition (every frame charged before validation) was already asserted; what
a frame could cost after that was not bounded: a flood of `__vars` or `zeige`
frames turned into one status publish per name per frame. Now one `__vars`
per 0.4 s is looked at, a frame over 5000 nodes or 48 KiB of shown values in
total is dropped before any rendering, and `zeige` is coalesced per name at
≤ 20 sentinels/s with the latest value flushed by the worker's idle tick and
at close.

**An insertion wrote an IndentationError.** Insertion used a fixed 4 spaces;
CodeMirror indents with 2 by default. Now the body line below an opener, else
the file's own unit, else 4 spaces — also the editor's `indentUnit`. Without a
cursor, the end of main stops before a trailing endless loop or `return` (Java
refuses code after them as unreachable), a one-line Java `main` is opened up,
and a Java program without `main` gets a German hint instead of code outside
the class.

**The rest**: a code save sends its Ziele only when there are any or they
changed (so a Ziele-free program saves against an older API too); a document
switch retires the last program's variable values; the tokenizer reads raw
strings and Unicode identifiers; a commented-out `pin()` defines nothing but
keeps its name reserved; the Variablen list scans once, not once per variable
(93 ms → ~2.5 ms for 120 variables); `Robot.zeige("x", null)` compiles (one
`Object` overload); a file switch no longer replays the previous file's caret;
the editor's knowledge builder moved into the lazy editor chunk (entry
−4.2 kB; the rest of the ~30 kB stays in the entry because the page creates
the code document synchronously; the build conditions of these two numbers
were not recorded).

### Unreleased, 2026-09-27 — a Python student gets the Sammlung, and stored Ziele finally reach code

The coding suite of 2026-09-20 gave Python and Java students a real editor and a
real runtime, but not the Sammlung. Read in the code before anything was
written: the drawer was gated on `!isCodeWorkflow`; the flyout cards live inside
Blockly; `CodeWorkspace` received `language`, `files` and `onFilesChange` and
nothing else; and `RunControls` hard-coded `destinations: []` for code — which
the server, correctly, treats as the AUTHORITATIVE document, so
`robot.move_to("Ablage")` worked only for names the program pinned itself.
Three controls were visible in a code program and silently did nothing:
„✋ Vormachen" (`TeachHost` returned on `!workspace`), the camera click-to-mark
and the simulator's „Ziel setzen".

**One contract, two documents — not a second drawer.** Everything that reached
„the document" (the drawer and its detail views, the Vormachen overlay and its
host) now reaches it through an asset document with one API: its Ziele store,
the index the drawer draws, „Benutzt in" rows and the jump to one, taken
names, a rename that rewrites the program, delete/restore, insertion, and where
the drawer sits. The Blockly implementation is a thin wrapper over the calls
the components made before, byte for byte, which is why every existing drawer,
overlay and host test ran unmodified; the code implementation reads the files
through the page. One test file runs the same assertions against both.

**Where a code program's Ziele live (migration 041).** In the row's
`blockly_json`, under the same `edubotics-destinations` key the Blockly
serializer writes — one format for both notations, and the snapshot trigger
versions it for free — and nothing else may be there: a CHECK is the floor, the
RPC refuses with 22023, and the route answers in German first.
`update_workflow_code` gained `p_blockly_json JSONB DEFAULT NULL` in the same
UPDATE (`COALESCE`), so one save is one version, and an older API's four named
arguments still resolve. Proven on a LOCAL Supabase stack only (a scratch copy
of the project, because the squashed baseline is not replayable from scratch —
`docs/KNOWN-ISSUES.md`): 21 assertions pass; the rollback restores 040's body
byte-for-byte and 040's own 16 assertions pass on the rolled-back state; 041
re-applied twice is idempotent and passes the 21 again; through local PostgREST
the four-named-argument call resolves on 041, the five-argument probe answers
PGRST202 without 041 (so an API deployed before its migration fails its own
`/health`), and the anon key is refused (42501).

**The page, where the ordering bug would have been.** A rename in the drawer
rewrites the code and awaits a save in the same tick. With the code refs
updated by an effect, that save sent the OLD text; so `applyCodeFiles` and the
one opener, `openCodeDocument`, write the refs synchronously, and a mutation
that moves the write back into an effect fails the same-tick test. The code
document's Ziele store is detached (no workspace), created once per opened
document — never `getDestinationStore(null)`, which would hand every code
program the same store.

**Names in code are an exact question.** A regex over raw text cannot tell a
call from the same characters inside a string or a comment, so the scanner is
a small tokenizer (Python's quotes, prefixes and triple quotes; Java's
comments, strings, text blocks and chars) and counts a name only when a string
literal is the WHOLE argument. A rename therefore rewrites only text it is sure
of, never a `pin()`/`pin_current()` definition, and a call inside a comment is
treated as Blockly treats a disabled block: listed as switched off, rewritten
too. The method set and which argument is an asset come from new `asset` tags
on `robot_api.py`'s rows, rendered into `robot_api.json` — never a second list.

**The editor is fed, not rebuilt.** An external edit (a rename, a drawer
insertion) used to replace the whole document, which threw the caret to line 1
and echoed the text back to the page; it is now the smallest change, not
echoed, and one Strg+Z undoes it. Completion inside `move_to("`, German
warnings for a name the Sammlung lacks, a hover and a drop target are wired in
from pure modules. The warnings needed their own ship switch: the parse
markers stay OFF (`CODE_LINT_LANGUAGES = []`, the 2026-09-21 noise gate), while
a missing Sammlung name is a fact the editor can know. One trap found on the
way: `@codemirror/lint` prints a diagnostic's `source` in its tooltip, and the
pure module's `source: 'asset'` would have been English on screen — the editor
strips it. Another: `forceLinting` only hurries a lint that is already pending,
so a changed Sammlung is signalled through the linter's `needsRefresh` first.

**Variables (O3, O8).** `zeige(name, wert)` is a public code-only row with no
block type (the 32-row bijection stays whole), rendered into both stubs and
`robot_api.json`; Java gets overloads that encode through the existing JSON
writer. For Python, the runner's line sampler — already a thread reading the
main thread's frame — now also sends `__vars` when the snapshot changed. That
rested on one question the spec made a gate: is reading `frame.f_locals` of the
MAIN thread from another thread safe on CPython 3.12 while `sys.monitoring` is
active? Measured, not argued, in the runner image built locally from
`docker/code_runner/` (CPython 3.12.3, linux/arm64 under Docker Desktop; the
host's CPython 3.12.13 agreed): a probe mutating locals,
closures and module globals under the debugger's LINE callback, sampled from a
second thread — 550 491 samples / 2 291 631 frame reads over 1 500 iterations
with zero result mismatches, zero exceptions on either thread and a closure
cell's reference count unchanged after the sampler was joined; and a
student-shaped `main.py` (module-level loops, PEP 709 inlined comprehensions
rebinding a global's name, closures) 3.37 M and 3.54 M samples with and
without reading module-frame `f_locals`, zero mismatches. VERDICT: SAFE, so the
full variant shipped (function locals, then module globals). The first host run
said UNSAFE: the probe's own harness frame held the cell being counted — the
sampler reads only project frames, and so does the corrected probe. Both new
frame kinds sit inside Rule §2's four conditions: charged before validation,
validated from their rows, answered by the server through `ctx.log` alone
(AST-fenced), stop semantics and the uid split untouched.

**What is proven where.** Unit and component tests (gui, cloud API, server,
React) plus the local Supabase stack and the runner-image probe above. Nothing
here has driven a real arm: a stored Ziel reaching `robot.move_to` on a
calibrated rig, the plane-tracked height matching Blockly's, the drop position
and the hover in a real WebView2, and the f_locals measurement on the amd64
image are rig gates (`docs/KNOWN-ISSUES.md`, CS-R1…CS-R5).

### Unreleased, 2026-09-20 — Roboter Studio learns to run real Python and real Java

The owner asked for „a full coding suite not just a add on to blocky" (A1). What
shipped is free-form Python and Java that actually drive the arm, in multi-file
projects with imports and the real standard libraries — which is what decided
the runtime: an in-process interpreter was rejected because a teaching-subset
Java parser „would have been a growing lie" (A4). So there is a fourth container,
`code_runner`, holding a real CPython 3.12 and a real JDK 21, and the student's
program reaches the robot over a unix socket.

**Rule §2 was opened deliberately and priced in advance.** A second execution
path drives the arm; the owner pre-approved it under four conditions that no
agent may descope, and all four are in `CLAUDE.md` now. The load-bearing one is
the least obvious: a rate budget at BOTH ends, because a unix socket carries
~466 000 calls/s and a boundary alone only relocates a flood. The server-side
bucket is charged for every DECODED frame, before validation, so an
invalid-frame flood is throttled too. The other three: Stop travels out-of-band
on its own control connection and `_run`'s `finally` never waits on the student
process (`CODE_STOP_DEADLINE_S` is DERIVED from its three parts, never a
literal); every frame is validated server-side from `robot_api`'s own rows,
because the runner ships `socket`, `subprocess` and `ctypes`; and the supervisor
runs as uid 0 with exactly `SETUID`/`SETGID`/`KILL` while the student runs as uid
10001, with tini as PID 1. A non-root supervisor was measured infeasible —
Docker grants it no effective capabilities, so it could neither spawn as another
uid nor signal it, and the plan's „user: non-root" was simply wrong.

**One table, five generated artifacts.** `workflow/robot_api.py` carries one row
per handler-table key, and the Python stub, the three Java files and the
editor's `robot_api.json` are all rendered from it and checked in, byte-equality
fenced. The protocol methods and `register_object` sit in the SAME shape, so the
client renderers and the server validator read one row rather than two
descriptions of one wire shape.

**`print()` is not a second output path.** It rides
`handlers/output.emit_student_text` — the same function the „melde"-Block uses —
and therefore inherits that function's bracket-sentinel strip, so
`print("[VAR:x=1]")` cannot forge a row in the Variablen inspector. It carries
its own `'ausgabe'` notice kind rather than the Block's, so a student reading the
Protokoll can tell which of the two produced a line.

**Errors are German at the right line, with one disclosed English exception.**
`code_errors_de.py` maps a fault kind to a sentence with `file`/`line`
placeholders and never interpolates the CPython or JVM message into it;
`robot_method` adds a `difflib` suggestion over the API names. The raw tool line
is shown anyway, as a separate `[TECHNIK] ` log entry beneath the German
sentence — decision A14, and now an INVARIANT in Rule §1 rather than a lapse
waiting to be „fixed": a student debugging real code benefits from the real
compiler message, and for Java `javac`'s text is the only thing that says what
was actually wrong.

**The debugger is Python-only and says so.** PEP 669 `sys.monitoring` is
effectively free — the installed hook measures ×1.02 against no hook
(`edubotics_debug.py`'s own figure; the decision file's ×0.96 was a different
probe) — because the LINE callback returns `DISABLE` for every location with no
breakpoint. That is also what makes `restart_events()`
mandatory on every mid-run breakpoint change: without it a location the callback
has already disabled never fires again (0 hits vs millions). The „where am I"
indicator is a sampler thread, never a per-line event. Java gets run and stop,
and the asymmetry is stated in the UI in both places a student looks for it —
„parity" is not claimed for something only one language has.

**An old image must fail LOUD.** The run payload carries a poison block,
`edubotics_code_program_v1`, which no handler table has ever held: an old server
reads only `blocks` and aborts by name in German instead of reporting a green run
that did nothing. The client refuses first anyway — `capabilities.code_languages`
must NAME the language, and absence is not permission.

**Students can define their own graspable object IN CODE** (A13), for that run
only, validated from the same `register_object` row: ranges are per-family
(`gripper_close_rad` is negative on the OMX and positive on both Feetech arms)
and a tag-id collision with the built-in type is a German refusal, not
last-writer-wins. Nothing is persisted and no table is touched — „Eigene Objekte"
keeps its reserved migration 037 and its whole design space.

**What the teacher gets** (A3): the programs as they stand and the snapshots the
student handed in („Abgeben"), read-only, behind `_assert_student_owned` and
scoped on the row's own student column — never on `workflows.classroom_id`, which
a client sets at create with no membership check.

**Corrections this round made, to documents that were wrong before it started.**
`StartWorkflow.srv` claimed the server validates against an „allowed-block-type
allowlist" (there has been none since the 2026-05 stripdown; the gate is „the
handler table has a key") and that „the safety envelope still gates motion at
runtime" (removed in the same stripdown — the arm-facing refusals live in
`workflow/handlers/`). `blocklyPayload.js` said „the 47 real `edubotics_*`
types"; there are **39**, counted from `blocks/*.js` and matching the server's
dispatch keys exactly, averaging 21.2 characters rather than 22.7 — the two
measured byte-per-drag figures stand, the set they were attributed to did not.
And W2's `schema-probe` job does not probe the schema: it imports `app.main`,
while `_validate_required_schema` is scheduled from an `on_event("startup")`
hook that a bare import never fires (`docs/KNOWN-ISSUES.md`).

**Two corrections to THIS round's own output, 2026-09-22, both found by
reversing a claim rather than re-reading it.** The debugger shipped a
`phase === 'error'` rung that highlighted the failing line, a matching
`.cm-edubotics-run-error` style, and a `CLAUDE.md` sentence asserting the
feature — and none of it could fire. `useRosTopicSubscription` answers an error
tick with `setWorkflowStatus` AND `setRunState('error')` in one callback, and
that terminal branch nulls `currentBlockId` and blanks `phase`, so the id the
server took care to publish is discarded on arrival. It passed CI because its
test preloaded `{phase:'error', currentBlockId:'main.py:L4'}` into a store — a
state the production reducers cannot reach; driven through the real three
dispatches the same component answers `data-highlight-line=""`. The rung, the
style and the sentence are gone, the test now drives the real sequence and pins
the CAUSE so it goes red if the reducer moves, and the richer fix — keeping the
id for `'error'` — is an owner call in `docs/KNOWN-ISSUES.md`, because it lives
in a file this round's grant forbids and needs a second edit nobody would guess
(`handleStart` clears five things but not `phase`). The same reducer, it turns
out, has been making `RunControls`' red „Fehler" pill dead for Blockly programs
since long before this branch. Second: §3.10 wired
`get_object_catalog_callback` to pass the resolved profile id into the optional
parameter the builder had carried unused since RS-56, which CLOSED the
long-standing latent item — but `CLAUDE.md` still ended that bullet with „the
wire response always carries the OMX variant" and `KNOWN-ISSUES` still carried
the entry twice, so the one commit whose purpose was document truth left three
sentences asserting the bug it had just fixed. Fixed; the fence is a wiring
test, because the payload stays byte-identical until a per-profile catalog
differs in a wire field — which is also why an un-wired optional parameter can
only ever be caught by one.

**Scale**: 10 images instead of 8 (the runner on amd64 and opi; the Jetson pair
gets neither manager nor runner, the whole tab being `jetsonIncompatible`), the
boot probe at 14 tables / 10 column sets / 20 RPCs, migration 040, and a third
`image_source_parity.sh` kind — without which an edit to the shipped stub
library or the supervisor would ship nothing, silently.

**Verified** at the end of the round: 147 vitest files / 2216 tests (was
132 / 2034 at the branch base; 2215 before the 2026-09-22 corrections above
added the positive control) with 0 failures and 2 expected failures — the
A16 noise gate, which shipped disabled by its own written exit
(`docs/KNOWN-ISSUES.md`); 2163 server tests (2159 passed, 4 skipped);
367 cloud-API; 1664 GUI (66 skipped — the 57 executed installer tests need
`pwsh`, absent on the build host); 594 pi-agent; 30 Jetson-agent; React lint
clean; `interfaces-validate` and `enum-parity` green.
The teacher-web image was built the way `ci.yml` builds it: all three
placeholder greps pass, `version.json`'s buildId is intact, and CodeMirror's
runtime tokens occur zero times in the entry chunk. **Not proven anywhere but
CI or a rig**: every amd64 image, the runner's amd64 size, the `.ps1` change
(no `pwsh` on the build host), and the six C-R gates.

### Unreleased, 2026-09-16 — the editor stops repairing what the student saved

Reported as „sometimes I get a gear and sometimes a + on some blocks". Five Blockly built-ins carry a mutator (`controls_if`, `lists_create_with`, `text_join`, the two `procedures_def*`), and `@blockly/block-plus-minus` replaces Blockly's gear with ⊕/⊖ only for blocks created AFTER it loads. Every build up to 2026-09-13 imported it AFTER `Blockly.inject`, so the program restored on the injection tick kept the gear while a block dragged in a moment later got the ⊕; a second visit to the page showed the opposite, and a reload flipped it back. `ff68457` had already fixed that by awaiting the plugin modules before inject (it was chasing „CSS already injected"), so the answer to the question as asked was „already fixed, not yet pushed". What the hunt for the same SHAPE — *what a student sees, or what gets SAVED, depends on load order, and fails silently* — turned up is this round's real content. Measured with real Blockly 12.5.1, the real plugin from `node_modules`, and the real editor component in jsdom; an independent auditor re-derived every claim from scratch and refuted one of them (undo of the ⊖ damage was never broken).

* **Removing a „Funktion" parameter silently re-shuffled the arguments.** `tu(x=11, y=22, z=33)` minus `x` became `tu(y=11, z=22)` with 33 left on the canvas — every value one parameter to the left. TWO causes, both required: Blockly's caller keeps arguments attached by identity only while the definition's mutator BUBBLE is open (with ⊕/⊖ there is never one), and the plugin writes `paramid` where core reads the case-sensitive `paramId`. Nothing downstream could notice: the server binds positionally against the definition's own names, which agree after the shift. `blocks/procedures.js` re-seats by identity — ids, falling back to parameter NAMES, because a document just reopened has not seen a definition change yet and therefore holds no ids, and applied on GROWTH as well, because growth is the undo. Removed arguments are unplugged with events ON, survivors re-seated inside `Events.disable()`; recording the survivors' moves too made undo fight the mutation and restore a mangled call.
* **A plain load rewrote 10 of 15 blocks in a realistic document.** Field validators run on `setValue`, and the serializer sets every saved value through it, so the name rules were judging bytes already on disk: „Ablage.1" → „Ablage1", a punctuation-only name → the block DEFAULT (two pins merging), 38 chars cut to 24, `Bewegung [2]` → `Bewegung 1` — a name that addresses a DIFFERENT recording. The rewrite then reached Redux and the autosave on the same tick, because Blockly delivers load events asynchronously; the `loadingInitial` flag that was supposed to suppress them was always false by the time they arrived (19 onChange calls with no user action). `Field.loadState` — the one hook only the serializer calls — is now the seam (`blocks/fieldLoad.js`), the flag gates on `FINISHED_LOADING` instead, and `blocks/savedValueWarnings.js` marks such a name on the block rather than repairing it.
* **The object type was the worst of them, and on the ordinary path.** A program loaded before the catalog arrives lost every `OBJECT_TYPE` to the „(lädt …)" placeholder, and `refreshObjectTypeDropdowns` then snapped each block to the FIRST catalog entry — a saved `kugel` became `wuerfel`, unundoably. The catalog fetch waits for `calibrated || simMode` while `EDUBOTICS_FORCE_RECALIBRATION` ships ON, so this is how every lesson starts; today's one-type catalog is the only reason it has been invisible. The field now keeps what was saved, offers it as „… (unbekannt)", and the refresh promotes only the placeholder. The teacher-web template editor, which has no rosbridge at all and published `__none__` on every block, seeds the shipped list from `blocks/objectCatalogDefaults.js`.
* **The editor could always build a list the server refuses.** ⊕ reached 43 sockets; `interpreter.py` stops the run at 21 FILLED ones. The comment there and in `CLAUDE.md` blamed „its mutator's own limit", which never existed in either Blockly or the plugin. The literal is now `MAX_LIST_CREATE_ITEMS`, the editor mirrors it as a keyed warning, and a contract test pins the threshold on both sides.
* **Four English strings, and the help pages.** The plugin's „variable:" on every parameter row, and the Ctrl+F bar's hardcoded „Search" / „Find next" / „Find previous" / „Close search bar". „Hilfe" keeps the 24 German pages in Blockly's catalog and drops the 38 English ones by HOST — the first attempt unregistered the whole menu entry believing all of them were English, which an independent verifier refuted by counting.
* **The Ziele/Positionen load path was the one silent path in that store** (`destinationStore.loadState`): a version it does not know dropped every entry and the next save wrote the loss back, with no message anywhere, while `add`/`rename`/`remove` all refuse in German. Unreachable today — one version, one writer — so it says what it dropped rather than changing any threshold.

**Deliberately not fixed:** the numeric clamps that still apply on load (tone Hz/s, toast seconds, `MAX_REPS`, `TIMEOUT`, the workspace X/Y/Z envelope). No editor path produces an out-of-range value; they arrive only from a hand-edited or imported file, and clamping keeps them inside the envelope the arm expects.

**Verified**: 132 vitest files / 2034 tests (was 129 / 2005) including `procedureParams.test.js` (5 of 7 fail without the fix), `loadKeepsSavedValues.test.js`, `savedValueWarnings.test.js` and five new assertions in `BlocklyWorkspace.test.jsx` that pin the plugin ordering through the production wiring; 2019 server tests; React lint clean.

### Unreleased, 2026-09-15 (later) — a rebuild needs proof, a stage is a cause, and a restart is asked for once

An independent review of `fix/installer-wsl-hardening` (the entry below) found it clearly better than `main` for the 2026-09-07 log, but four places where it narrowed a defect class and called it closed. All four were reproduced first with the reviewer's own replay harness (real scripts under pwsh, a fake UTF-16LE `wsl`, the real GUI methods).

**1. A failed read was still treated as a missing stamp.** An existing distro whose VM fails with any code outside the four HCS tokens — `Wsl/Service/CreateInstance/CreateVm/MountVhd/HCS/0x80070032` (reported after 24H2), `HCS_E_CONNECTION_TIMEOUT`, `CreateVm/HCS/0x80070422` — still read as „no stamp": exit 12, the false line „Vorhandene Rootfs-Version '' passt nicht zur neuen Version '7'", „Installer erneut ausführen", and after the installer's consent `wsl --unregister` of an intact distro. Adding tokens would only have narrowed it again, so the rule inverted: the stamp is now read by ONE command inside the distro that prints `EDUBOTICS_VM_UP` and then the stamp or `EDUBOTICS_STAMP_ABSENT`. A rebuild happens only on „VM up + absent" or „VM up + different"; everything else exits 11 before any unregister, whatever consent was given, in `import_edubotics_wsl.ps1::Get-ExistingDistroStamp` and `robotis_ai_setup.iss::ProbeDistroStamp` alike (same script, pinned). The disclosed price: a distro whose VHDX is truly gone is no longer rebuilt automatically.

**2. Four tokens were not a classifier.** WSL prints a contextualized path (microsoft/WSL `src/windows/common/ExecutionContext.h`): the active contexts, then the error. The classifier now reads the STAGE — `CreateVm` → hypervisor, `MountVhd`/`AttachDisk`/`MountDisk` → disk (a disk stage outranks the `CreateVm` it sits in), the two HCS codes outrank any stage, a full disk is disk in any stage — and returns the code, which every remedy now quotes. Two new remedy kinds, Disk and Unclassified; the Service problem line no longer names a cause the code does not. The GUI has a twin (`wsl_bridge.classify_wsl_failure`) compared with the .ps1 on every corpus row.

**3. A registered distro with a dead VM got no diagnosis.** With no flag, finalize never runs, so the student saw „EduBotics-Umgebung konnte nicht gestartet werden." after a two-minute dockerd wait. The GUI now starts the distro with a sentinel probe (`wsl --exec /bin/echo EDUBOTICS_VM_UP`), classifies what wsl said, and shows the remedy at once when wsl named a class; an unnamed miss still waits for dockerd and probes again. The dialog title for every such remedy is „EduBotics-Umgebung kann nicht starten" — „Virtualisierung nicht verfügbar" was true of one kind.

**4. A restart was asked for forever.** On a PC whose `wsl --status` fails every boot, Phase 0's `wsl --install` refreshed the flag in every boot, so every restart ended in exit 10 again (replayed across three restarts). finalize now records the boot and the rung it asked in (`.restart_requested`); the same rung after a real restart (`LastBootUpTime` more than 60 s later — Fast Startup's shutdown does not move it) is exit 11 „Ein Neustart hat nicht geholfen". A restart that uncovers a DIFFERENT reason gets its own restart. The reviewer's loop replay had modelled restarts 2 s apart, which no PC does; the replay used here moves the boot by minutes.

**Verified** by 17 new executed tests (57 in the module), 6 new GUI tests and two rewritten pin tests (the remedy pairs, the stamp probe's script and sentinels), the adapted replay harness (both loop variants, the two dead-VM upgrades, a healthy stampless distro, a fresh zero-distro PC, a normal upgrade and the field sessions), an Inno Setup compile with a broken control inside the new function, and a mutation set per item (`docs/plans/`, gitignored). What the review listed as items 5–8 is recorded as OPEN in `docs/KNOWN-ISSUES.md`.

### Unreleased, 2026-09-15 — the remedy follows proof, and a WSL that does not answer is not a missing distro

A deep review of PR #28 plus its eleven follow-ups (branch `fix/installer-wsl-hardening`) found that the 2026-09-07 import failure was now classified correctly but several things the student saw were still untrue, and that the PR's own story (fresh install, never rebooted) was unproven: 80 s after the last HCS failure the same PC listed the distro and answered from dockerd, which fits a WSL/HCS service that was DOWN just as well as a missing reboot.

**What the review measured and this round fixed.**
* **Exit 11 blamed VT-x in the BIOS whatever was proven** — in one executed probe the transcript read `Ergebnis: Ready`, „Virtualisierung ist aktiv", and then „nicht verfügbar (VT-x/AMD-V)". The remedy is now chosen by `Get-HypervisorRemedyKind` (Firmware only on two genuine CIM `$false`s; Feature on `HCS_E_HYPERV_NOT_INSTALLED`; otherwise Service), declared once per kind in finalize and carried to the GUI in the FAILED marker. The CIM values, the `vmcompute`/`WslService` state and `wsl --version` are written into the transcript.
* **A CIM reading could lock a PC out forever**: rung 5 (`VirtualizationDisabled`) refused before the import on every launch. It now warns and imports; only wsl's own failure exits 11.
* **Phase 0 exited 10 on the flag's bare existence** after its child (live hypervisor, minutes-old flag, one `wsl --status` hiccup → exit 10, where the verdict says Ready). The verdict gate decides now.
* **A failed `wsl --list` meant „not registered" in five places** — GUI, `device_manager`, finalize, import, preflight — so a not-answering WSL was routed into an import and told „Installer erneut ausführen". Registration is three-way everywhere, with the per-user Lxss store as tie-breaker (a fresh PC's zero-distro listing can exit non-zero with a localized sentence).
* **The usbipd repair printed „A REBOOT IS REQUIRED to complete WSL2 installation" for a stale flag** and skipped `wsl --update`; an own reboot reason also failed to refresh an existing flag's write time (so exit 11 instead of 10). Split and fixed.
* **„Ein ausstehender Windows-Neustart hat die Einrichtung unterbrochen." was printed whenever the flag existed** — false in the field log's last block. Reboot texts now say „Neu starten, nicht Herunterfahren" (Fast Startup).
* **„Arme scannen" ran during finalize** (field log, 14:14) and after exit 10/11 fell back to „Installer erneut ausführen". It is refused until setup is finished, with the reason this session concluded.
* **The installer still showed its data-loss consent box over a distro whose VM could not start.** `.iss::DistroVmCannotStart` (same four tokens as the PowerShell classifier, pinned by a test) skips it; compiled under Inno Setup 6.7.1, runtime unmeasured. *(Narrowed, not closed — the next entry replaces the token check with a proof rule. Its comment's „finalize reports the hypervisor remedy on next launch" was also untrue: with no flag, finalize never runs.)*
* `ERROR_VM_NOT_AVAILABLE` was in the classifier with no WSL build or report that emits it — removed.

**How it was verified.** 40 executed pwsh tests (up from 20), including the registration resolver over its whole input table against the GUI's Python twin; 31 mutations of load-bearing behaviour, 30 killed, one (finalize's pre-import Unresponsive refusal) surviving by design because import refuses the same state. The four sessions of the field log were replayed end to end through the real scripts and GUI methods. Seventeen source-grep tests fully superseded by executed ones were deleted (the ladder order, the classifier greps, the custody greps, the import-capture greps, the dd-reason grep); the structural fences — one spelling per proof, no private copy in finalize, one marker writer, one exit-11 path, the dot-source contracts — stayed.

### Unreleased, 2026-09-13 (Sammlung) — one home for everything a student makes

**The problem was that a student's own things lived in four places, two of which could not be trusted.** Recordings were rows in `workflow_trajectories` reached through a dock tab („Aufnehmen", `RecordPanel`), Positionen were robot-local RAM behind a Kamera-tab „Position merken" button, camera Ziele asked for a name in a `window.prompt`, and variables had no home at all. The robot-local half was worse than inconvenient: `capture_pose_callback`/`mark_destination_callback` store under automatic names every student on a rig shares, and the run fell back to them — measured on a real sim `WorkflowManager`, student B's „Position 1" silently answered student A's program. The owner decisions (D1–D11) turned that into one round: a „Sammlung" of four toolbox groups and a drawer, Ziele/Positionen as DOCUMENT content, one keyboard teaching surface („✋ Vormachen") for hand and leader arm, and simulator previews for everything.

**What shipped, per work package** (18 commits, `131e2e1`…`888b0ab`, two of them verifier fix rounds):
- **WP1 (server)** — `/workflow/start` carries a `destinations` sibling; with it the document is AUTHORITATIVE (program statements > payload; robot-local entries only for an older client), `kind` maps to `plane_tracked` in code, and `_ik_precheck` checks a `destination_ref` against the stored destinations. The three sibling parsers no longer let a 401-digit integer's `OverflowError` escape `start()`. New node fence `test_preview_node_wiring.py`: a sim start with a LIVE leader never reaches the real publisher, torque or real manager.
- **WP2 (cloud)** — `PATCH /workflows/{id}/trajectories/{tid}` renames every row sharing the target's name in one owner-scoped UPDATE; a per-user `PATCH /workflows` rate rule (30/min).
- **WP3/WP4 (React foundations)** — the `edubotics-destinations` serializer (per-workspace store, undoable `edubotics_destinations_change` event, registered in `registerAllBlocksOnce`), the `studioAssets` slice, ONE save path (`saveWorkflowNow`), no remount on a token refresh or the first save, the camera click without a prompt.
- **WP5/WP6 (Sammlung)** — four dynamic toolbox groups with custom flyout CARDS (the spike passed all six criteria against real Blockly 12.5.1; Plan B stays a test seam), keyed missing-reference warnings, the drawer (rename, delete with „Rückgängig", usages, versions).
- **WP7a/WP7b (Vormachen, hand mode)** — `teach/useTeachSession` with ONE FIFO service queue, the overlay and host, D5 auto-save on the first kept take, D7 one warned glide at „Fertig"; `RecordPanel` and „Position merken" retired.
- **WP8** — recording clean-up + review strip, Ziel-by-touch plausibility, „Als Programm einfügen". **WP9** — simulator previews (a preview is a `vorschau-…` sim run). **WP10** — Ziel/Position markers on the twin and the 2D table, „Ziel setzen" in the simulator. **WP11a/b** — `WorkshopCapturePose` returns the joint vector (additive `.srv`), the ghost arm, „Greifer merken". **WP12a/b (D8)** — leader-arm Vormachen: a separate `on_leader_teach` claim that keeps the teleop e-stop ARMED, data stops that discard, and leader mode in the same overlay. **WP13** — variable value history and point markers. **WP14** — this consolidation.

**The code corrected the design in nine places that changed what was built.** (1) A per-id recording rename whose clash check is `name == new AND id != target` 409s the SECOND version of a multi-version name against the first already-renamed row, so the route renames every row sharing the name in ONE UPDATE. (2) `WorkshopPage`'s hydrate effect keyed on `accessToken`, so every Supabase `TOKEN_REFRESHED` re-fetched the workflow and remounted the editor under a working student, and `handleSave`'s `setSelectedWorkflowId(created.id)` did the same right after a first save — with D5 that would have wiped a Position captured during the auto-save round-trip; the effect now keys on `!!accessToken` and skips the id the page itself created. (3) A plain JS store emits no Blockly event, so autosave, the run payload, the unsaved marker and undo would never have seen a new Ziel — hence the undoable custom event. (4) A single 5 cm „this touch is too high" threshold is wrong on every arm: the OMX FK TCP sits `ik_solver._TOOL_TIP_EXT_M` (0.04 m) above the fingertips, the Feetech TCP IS the fingertip — per-arm expected height + 30 mm, lockstepped to the Python constant. (5) The design's preview gate `recordPanelRecording` retired with RecordPanel, and a new `leader` gate was added because a sim run sets `on_workflow`, which gates the teleop e-stop OFF while a live leader still drives the follower (owner decision B1, pre-existing on the server). (6) The document became AUTHORITATIVE whenever the payload carries `destinations`, instead of the design's robot-local lowest-precedence fallback — the fallback's only legitimate user (the old „Position merken") is retired in the same image, and the fallback is exactly what resolved another student's point. (7) Blockly's toolbox is `position:absolute; z-index:70` in the ROOT stacking context (no ancestor creates one), so it painted over the drawer, the Vormachen overlay and even the existing `z-60` CollisionModal (measured in headless Chrome); `isolation: isolate` on the editor host fixes all three. (8) A save that JOINS an in-flight save reported `ok` for a document it never sent and gave two back-to-back keeps two D5 toasts; `saveWorkflowNow` coalesces into one follow-up that serialises when it starts. (9) Manual service calls overlap at the server: a `hand_guide(false)` landing inside a keepalive `hand_guide(true)`'s claim-to-lock window left the arm limp with `on_manual False` (measured with the real extracted callbacks) — the server fix is the manual-mode arbiter (ask-first), so the client serialises every call through one FIFO queue.

**The flyout spike passed, so cards ship.** Against real Blockly 12.5.1 in jsdom (`sammlung/__tests__/AssetCardInflater.test.jsx`): (a) the callback opens a card item in the real flyout; (b) FocusManager focus lands on the card's `<g>`; (c) through the workspace Navigator the card's sibling is its prefilled block (a raw policy returns the separator Blockly inserts after every item); (d) ▶ dispatches exactly one preview and never starts a gesture; (e) Blockly disposes flyout items on RE-POPULATE, never on hide, and a card leaks no listener; (f) a ▶ tap no longer captures Blockly's touch identifier — the naive stop-propagation binding left every later touch in the editor ignored, which a mouse hides.

**Three spec review rounds and the per-WP verifier triads folded in more than the design had.** The review rounds replaced a fixed real-arm-preview window with an exit on OBSERVED stillness (`/workshop/replay` answers when the drive starts, and the velocity floor stretched a measured 30 s take to 39.18 s — no timer can be right), gave the relock transition a state precondition, found the touch-identifier trap above, and found that a still arm returns ONE sample, which `extract_points` refuses. The verifier rounds that needed fix commits: WP6 — undoing the delete of an OLDER recording version re-created the row with `created_at` NOW, silently making the old take the one a replay plays (`restoreKeepsPlayedTake` now refuses); WP7a — teardown did not wait for an in-flight KEEPALIVE the way it waited for a record start, re-opening the limp-arm window above.

**What stays open** is recorded as ONE entry at the top of `docs/KNOWN-ISSUES.md`: rig gates S-R1…S-R12 and L-R1…L-R7 (nothing physical, rendered or classroom-facing is proven in CI), owner decision B1, open risks R1…R16 (R9, R13, R14 are the manual-mode arbiter — ask-first; R15 is a sim-table Ziel on an uncalibrated real rig, fenced only by the UI) and the fourteen non-goals with their reopen triggers.

### Unreleased, 2026-09-13 (later) — „I recorded 15 seconds and the robot did not move at all"

**The cause was a controller rule nobody had checked against.** ros2_controllers' JointTrajectoryController (≥ 4.0.0, i.e. every Jazzy build) drops any trajectory whose LAST point carries a non-zero velocity (`allow_nonzero_velocity_at_trajectory_end` defaults false; the overlay does not set it), logging one line nobody reads. The „smooth replay" work attached central-difference velocities to every point and published ~1 s chunks, so every chunk but the final one ended mid-motion. Measured through the real `resegment_trajectory` + `chunked_publish` on a 15 s take: 13 of 14 chunks rejected, 0.8 s of 16.4 s accepted. With the arm already re-locked at the recording's end, that last 0.8 s goes nowhere. Replay is now position-only — the shape every workflow move has always sent — and the daemon's own silent aborts now toast in German.

**Then the owner asked for the same class on every arm, and two independent audits (one per servo family, simulating the real code against each receiver's rules) found more.** Fixed: the command-rail publisher was created on first use, so a fresh server's first message — usually the new pre-torque hold — could be sent before DDS discovery and lost (now created at boot, and the hold waits for a matched subscriber); an edu6 joint4/joint6 turned across ±180° by hand replayed as a 337° spin (now refused in German); an edu1 take in which the OPEN claw touched the table was refused as under it (the floor check now credits a provable under-estimate of the claw tip's rise); a take was discarded when the stop could not re-lock the arm (now kept); `/workshop/replay` built its lead-in from a pose up to 30 s stale (now rebuilt after it owns and torques the arm); a program on a limp Feetech arm finished green with no motion (a real start now asserts torque); sub-millisecond crafted timestamps collapsed to equal nanoseconds and were dropped (floored at 1 ms). Verifier findings on the first round were folded in too: the hold is sent twice (a sagging limp arm is not pulled back up), accepts a stale readback only before energising (the solve callback starves `/joint_states`), a „Stopp" that lost its race no longer claims the arm stopped, the glide cannot start over a limp arm, and — measured on the real OMX solver — the manual glide now floor-checks the OMX's direct leg (4,193 of 20,069 near-table starts pressed a link through the table) with a straight-up lift or a German refusal.

**Then the owner approved the three Rule §2 changes the audits had surfaced.** Replay joins recorded samples linearly with the 0.6 × limit floor measured on the velocity actually commanded (a 2.8 rad/s take went from +76 % playback time to its recorded 15.00 s, peak command 2.85 of 2.88 rad/s; golden fixtures regenerated for exactly `resegment`, `resegment_velocities` and `sim_workflow_vector`). Collision recovery reboots, holds the measured pose, then torques — each awaited on its own thread — and keeps a failed joint for the retry. And the Blockly `home` block on the OMX now lifts first or refuses where its direct line would press the table. **The final verifier triad then refuted two of this round's own claims, and both were rebuilt.** The edu1 claw-rise quadratic was NOT an under-estimate: re-deriving the tip height from the shipped finger meshes showed the tips dip 0.64 mm before they rise (the pivots sit 9.25 mm off the tool axis) and the quadratic over-credited by up to 1.88 mm — it is now a table of per-band minima generated from the meshes, with a test that recomputes the mesh curve. And the OMX "straight-up lift" re-solved strict-vertical IK above the TCP, which from a non-vertical start picks another branch (up to an extra base turn) — it is now a small joint-space via search that never touches joint1 or the roll. Also closed: the lead-in could turn a full-circle joint the long way round, a failed latched-joint recovery could poison the next trip, the point model judged the OMX against the touch-off height (~40 mm above the surface its finger samples reach) instead of z = 0, and the recovery's service replies sat on the default callback group. **Still open:** the leader-sync gripper sign (rig check first) and `go_to_observation_pose`, which kept the unchecked planner.

### Unreleased, 2026-09-13 — the arm jumped home, and recordings could not be replayed

The report: in Roboter Studio „when I record something it's not playable and the arm does not execute the correct movement", and after „Tisch vermessen" and after „Arm freischalten" (teaching a Ziel) the arm „jumps instantly back to its home pose — this is dangerous".

**The jump (OMX).** No code ever commanded HOME at those moments — every one of them only re-torques (`_retorque_follower_or_keep_locked`). The arm moved anyway because the follower's JointTrajectoryController keeps the reference it held before the torque-off (after the Startseite activation that is HOME) and nothing replaces it while the arm is limp; the follower xacro sets Drive Mode 4, a 50 ms TIME-based profile, so Torque Enable drove the hand-guided arm back to that reference in ~50 ms — „instantly", as reported. The Feetech driver never had this (its `set_torque(True)` seeds `Goal = Present` and it drops trajectories while limp). Fix: every ros2_control re-torque first publishes a hold at the measured pose and lets the controller adopt it; the Feetech path is untouched. Unmeasured on a rig (KNOWN-ISSUES H1).

**The glide home (all arms, owner-specified).** Re-locking in place leaves the arm at the table after a touch-off, so the way home became its own step: `/workshop/jog` mode `'home'` — the `home` block's floor-aware planner, each leg stretched to a 1.0 rad/s quintic peak (≥ 3 s), a stop that holds, an arrival check — called only by a React dialog that warns and counts down 5 s („Jetzt fahren" / „Hier stehen lassen" / „Stopp"). The first draft put the dialog in `TableTouchStep`; the touch-off's own success advances the wizard and unmounted it, silently cancelling the countdown, so the prompt now lives in a provider at WorkshopPage level. Before shipping the OMX's direct leg, the OMX TCP was measured along it from 3,890 table-tap poses: it never dips below its start.

**„Not playable".** Two confirmed defects, one measured limit. (1) A full-precision recording serialises at ~19 characters per value and passed the cloud's 256 KiB trajectory cap after ~76 s of continuous 7-wide motion (~66 s on edu6) while the recorder allows 120 s: the save failed with a 413 and the take could never reach a program. Samples are now rounded to 1e-4 rad / 1 ms (≈15× finer than either encoder), 120 s = 176 / 201 KiB, mirrored client-side for old rows; RunControls also names recordings as the cause when a run payload exceeds the server's cap. (2) RecordPanel called `hand_guide(false)` on stop AND again on „Speichern"/„Verwerfen" — and that call is the universal manual abort, while the preview service returns as soon as the replay starts, so saving during a „Vorschau" stopped the arm part-way through the motion. The panel now closes its session once, awaited. Measured and NOT changed: the replay velocity floor time-stretches hand motion above ~1.54 rad/s (1.28× at a 2.63 rad/s peak) because it treats every 40 ms sample pair as a quintic; the path is preserved and relaxing the floor is a Rule §2 call (KNOWN-ISSUES).

### Unreleased, 2026-09-11 — a reboot inferred from a proxy, and an import that could not read its own error

A German school PC (GUI 2.18.0, 2026-09-07) looped across launches. The pasted Protokoll holds four blocks; blocks 2 and 3 are byte-identical down to the transcript `Endzeit` stamps (a paste duplicate — a re-run writes fresh stamps). In block 2 the GUI's usbipd repair ran `install_prerequisites.ps1`, whose output included „A REBOOT IS REQUIRED to complete WSL2 installation.", printed „Reparatur erfolgreich", and seven seconds later auto-ran finalize, which printed `VirtualMachinePlatform = Enabled`, `Microsoft-Windows-Subsystem-Linux = Enabled`, „OK: Neustart bereits erfolgt — die Windows-Features sind aktiv." and imported into a hypervisor that could not have started: `Wsl/Service/RegisterDistro/CreateVm/HCS/HCS_E_SERVICE_NOT_AVAILABLE`, exit -1, followed by the one hardcoded remedy the import had — antivirus, disk space — in a transcript where the 20 GB precheck and the rootfs SHA-256 had both just passed.

**Two answers to one question, and the weaker guarded the import.** `finalize_install.ps1` had a private `Test-RebootStillPending` that asked the feature store for `EnablePending`; `verify_system.ps1` compared the flag's mtime to `LastBootUpTime` and its comment claimed the two were the same check. They disagree on exactly the state a fresh install lands in, because `.reboot_required` is set when `wsl --install --no-distribution` merely RAN. PR #28 replaced both with `virtualization_ready.ps1` (one state reader, three named proofs, two policies, a ladder that asks „is the hypervisor LIVE" before it infers anything from a boot time), gave the import a classifier that reads the ASCII error CODE, and added exit 11 for the no-hypervisor class.

**Verifying it by execution found what reading could not.** Nothing in PR #28 had been run; the portable pwsh 7.6.6 ran all of it, with the Windows cmdlets mocked and a fake `wsl` that writes UTF-16LE to stdout the way `WslClient::Main` does (`PrintMessage` defaults to stdout; the CRT is `_O_U16TEXT` unless `WSL_UTF8=1`). The field state now exits 10 having asked `wsl` nothing but `--status` (origin/main: exit 1, `--import` called, the disk advice). Three things did not hold:

* **The `.prev.log` rotation was dead on the one path that uses it.** `_prompt_finalize_install::_finalize_worker` deleted `edubotics_finalize.log` before launching finalize, so finalize's new rotation never found anything at `-LogPath`. The GUI now rotates.
* **The classifier was only as safe as its caller.** It stripped whitespace (for `Out-String` wrapping) but not NULs, and Windows PowerShell 5.1 decodes wsl.exe's UTF-16LE in the OEM code page — every ASCII character followed by U+0000. Text still carrying them classified as "", i.e. the old disk triad over a hypervisor fault; deleting the import's own NUL strip left the PR's suite green. It now strips `[\s\x00]`.
* **A third answer survived in `preflight_system.ps1`**, which printed „[OK] WSL2 aktiv" on `wsl --status` alone — in block 1, above the same HCS failure. It now asks the verdict.

The PR's tests were almost all source greps, on the premise that pwsh is not available in CI. The ubuntu-latest image ships it; `tests/test_installer_pwsh_executed.py` now runs the ladder over 2400 states, the classifier over real codes and byte shapes, finalize → import end to end and the preflight line. Eight non-equivalent mutations of load-bearing behaviour survived the greps (`-le`→`-lt`, an untrimmed dd reason, EnablePending read on one feature only, the VirtualizationDisabled verdict exiting 1, a real flag-gate around the verdict, the import's NUL strip deleted, the custody mtime dropped, finalize's rotation reverted); all eight are killed by the executed suite. Separately, the PR added a docstring with an invalid `\}` escape — a SyntaxWarning today, a SyntaxError in a future Python.

**A fourth, found by executing a neighbouring path.** An existing distro whose VM cannot start fails the rootfs-stamp read too, and an unreadable stamp is the designed trigger for the one-final re-import: finalize then exited 12 („Neuaufbau erforderlich"), and the installer's Step 4, after its consent box, unregistered the distro — every volume — before failing `wsl --import` on the same hypervisor. Import now classifies that read and refuses on proof before anything is destroyed.

**What the log cannot settle.** Block 4 (14:14:10) shows the distro registered and dockerd answering 81 s after block 2's import failed; a successful import in between needs a reboot plus the 1-3 minute import, so block 4 is not the block-2 machine. Whether block 1 is (usbipd found on PATH at 13:51, absent by 14:12; `wsl --status` passing, then failing) needs a reverting event — a restore system such as Dr. Kaiser PC-Wächter, Faronics Deep Freeze or UWF — or a second PC. On such a PC the new exit 10 is the right sentence and still an endless loop; that, `hypervisorlaunchtype off` and a disabled `vmcompute` are recorded in `docs/KNOWN-ISSUES.md`.

### Unreleased, 2026-09-11 — the trash can and the zoom buttons were never really there

The report: in the Roboter-Studio block canvas "the scrollbars move strangely, sometimes over the blocks, and the trash can and the plus and minus disappear when I scroll with the mouse". It was not one bug. Four independent causes stacked, each reproduced in the real app (dev server AND a production build) with Playwright and a mocked rosbridge before anything was changed.

**1. Blockly never heard the editor change size.** Blockly 12.5.1 has no ResizeObserver; it re-measures only on a window `resize`. `WorkshopPage` called `svgResize` on dock width/collapse/sim swap only — every HEIGHT change went unmeasured. Measured at 1366×768: opening the Code-Vorschau shrank the visible box 449 → 377 px while the SVG stayed 447, hiding the horizontal scrollbar entirely and 60 % of the trash can; closing it after any heal left the SVG shorter than its box, so the scrollbars and trash floated inside the canvas over the blocks — the "scrollbar over the blocks". The Protokoll auto-opens on every Start, so this fired the moment a student ran a program. At 1760 px wide the toolbar re-wrapped BY ITSELF when the autosave label changed (69 → 47 px) and left Blockly stale with nobody touching anything.

**2. A min-height made Blockly lay out for more than was visible.** `min-h-[420px]` on the Blockly div inside an `overflow-hidden` wrapper: whenever less than 420 px showed, the horizontal scrollbar, the bottom of the vertical one and the trash can were drawn into the clipped strip. On 1920×1080 at 150 % (≈1280×690 CSS) that was the IDLE state in the simulator (scrollbar 51 px, trash 16 px hidden). `svgResize` could never heal it — it measures the floored div. Below 768 px wide the same floor pushed the editor 125 px into the stacked dock, with Blockly's toolbox (z-index 70) painted over the dock panels.

**3. The mouse wheel zoomed.** `move.wheel:false` + `zoom.wheel:true`: every notch (~100 px delta) was two 1.2 zoom steps, ×1.44, so two notches reached the 0.5/1.5 clamp and the scrollbar thumbs jumped in size ("the scrollbars move strangely"). Zoomed-in blocks slid into the corner, where core draws the trash can UNDER the block layer and the zoom icons at 40 % opacity — the exact screenshot of the report was reproduced.

**4. Four of seven plugins had never loaded.** `Blockly.Css.register` throws „CSS already injected" once any workspace exists; backpack, zoom-to-fit, minimap and multiselect register CSS at module top level and were `import()`ed AFTER inject — so every browser page load rejected them, since `deef761`, with a `console.warn` as the only trace. The jsdom payload test imported the backpack before any inject, so the suite stayed green, and CLAUDE.md's "FIVE serializers (… backpack)" was true only in tests. Forcing them to load showed the next trap: the minimap (positioned against the wrong containing block) covered the zoom-to-fit button and the trash can — a naive "fix the imports" would have recreated the reported symptom — and multiselect's `init({})` throws on Blockly 12 (peer `>=11 <12`).

**The fix (owner-chosen: wheel scrolls; keep backpack + zoom-to-fit, drop minimap + multiselect; shrink + cap the dock; German „Vorschläge" text).** A ResizeObserver re-fits on every host size change; no min-height in the clip chain; plugin modules load before inject (one module-level promise), initialise before the initial load; wheel scrolls and Ctrl/⌘+wheel zooms. Verification then exposed the next layer, both fixed in the same pass: the Code-Vorschau's fixed 16rem preview squeezed an honest editor to ~50–90 px on short screens (now `min(16rem, 22vh)`), and at mid heights Blockly's bump algorithm left corner controls HALF-drawn — the plugin controls registered ahead of the zoom cluster, so the zoom +/− went over the top edge first. Plugin controls now lay out after the core ones, and any control that does not fit whole is hidden (a hidden trash/backpack also stops taking drops). The narrow stacked dock became `h-1/2`, which also fixed an older collapse: two open panels (`flex: n 1 0px`) in a content-sized dock were zero-height.

**Then three independent verifiers (adversarial diff / end-to-end delivery / regression + blast radius) found four more things, all fixed in the same pass.** The one that mattered: making the backpack actually LOAD also made its five hardcoded ENGLISH `Blockly.Msg` strings reachable — Blockly's German catalog defines none of them — so a student right-clicking a block would have read „Copy to Backpack" in an otherwise German editor, and the CI German lint is a Python AST walker that structurally cannot see React. `germanizeBackpackMenu` assigns them before any `Backpack` is constructed, because two of the entries capture their text at registration. Also: the shown-control set was not MONOTONE in height (the backpack is top-anchored, so shrinking past ~315 px made it vanish while zoom-to-fit popped back in — a flicker while dragging the dock divider) and now cascades by priority; the autosave's 256 KB cap was measuring plugin state the server never receives, so unbounded `suggested-blocks` growth could kill a crash-recovery snapshot behind a „zu groß" toast that named the wrong thing, and it now falls back to the slimmed document; and a throw between `inject` and the end of setup could leave an undisposed workspace, so a minimal teardown is installed the moment the workspace exists.

**Verified** across 8 viewports × real/sim × 5 layout states + a wheel check (all pass), in the production bundle, by a rendered German right-click menu in a real browser, and by `BlocklyWorkspace.test.jsx` (real Blockly + plugins in jsdom), which fails 13 of its cases against the pre-fix component — the „CSS already injected" error appearing inside the first one. Each fix above has a test that fails without it (checked by probe copies of the pre-fix files). Deliberately not changed: the „Galerie" switch still unmounts the dock and run bar without a guard, and `UrdfTwin` still has no error boundary — both in `docs/KNOWN-ISSUES.md`, owner-deferred.

### Unreleased, 2026-09-11 — the simulator played one second of motion in 0.02 ms

The report was "the simulation is very laggy". It was not a rendering or CPU problem: the 3D pane paints on demand, and almost nothing arrived to paint.

**The mechanism.** `chunked_publish` hands `ctx.publisher` one second of 30 Hz waypoints, then sleeps that second. On the rig that is correct — the chunk goes to the follower's JointTrajectoryController, which moves through the points over their `time_from_start`. `SimArm.publish` had no controller and forwarded all 30 to `/sim/joint_states` in a tight loop. Measured with the real `build_segment` + `chunked_publish` + `SimArm`: a 3 s move left as three 30-pose bursts, each 0.02 ms wide, one second apart. `UrdfTwin` subscribed with `throttle_rate 100 / queue_length 1` (newest wins), so the browser received 6 of the 90 poses and snapped to each: jumps up to 48° in one frame, the drawn arm up to 45° AHEAD of the program, freezes of ~0.9 s. The docstring of `_publish_sim_joint_state` claimed "the React twin interpolates between received poses" — it did not, which is probably why nobody looked.

**The fix, in two halves that each stand alone.** Server: `SimArm(frame_sink=)` gives the sim its controller — `_TrajectoryPlayer` plays each chunk at its own times on a daemon thread with JTC semantics (a newer chunk preempts after flushing what is due; `cancel()` is atomic w.r.t. emission and runs first in `set_objects`). Client: every `UrdfTwin` (all four mounts, real and sim) now draws a snapshot-interpolated pose on the publisher's stamps, 100 ms behind the data, instead of the newest message. Re-measured end to end (real server code, modelled rosbridge queue, a port of the interpolator at 60 Hz), identical on all four profiles: before 6 msgs / max error 44.6° / max jump per frame 48.4° / longest freeze 883 ms; after 90 msgs / ≤ 0.9° from the true path (shifted by the designed 100 ms) / max jump 0.89° — which is exactly the move's own peak speed over one 60 Hz frame — / no freeze. The real-arm twins (10 Hz snap before, 30 Hz blended after), modelled as brisk teleop with in-order jitter and 60 ms main-thread stalls: max error 33.0° → 0.2°, max per-frame jump 19.1° → 3.25° against 3.20° of actual motion.

**Four correctness defects found on the way, all fixed.** (1) `_sim_idle_republish` returned for the whole run, but a run only streams while the arm moves: a „warte" or a breakpoint of > 3 s tripped the twin's staleness watchdog and put „Wartet auf Gelenkdaten …" over a working simulator. The heartbeat is now "quiet for 0.45 s", mid-run included. (2) The world was judged once per CHUNK at the chunk's END pose, so a replay that closed the jaws while moving looked for the cube a chunk of motion away and missed it (outside the 6 cm capture radius), and a moving release dropped the cube at the chunk end. Now per waypoint, still synchronous in `publish()` so the runtime stays deterministic. (3) `/sim/objects` was mutated at chunk publish, up to a second ahead of the pose on screen; played frames now carry the scene as of their own waypoint, the heartbeat re-sends the last PUBLISHED payload, and `useSimObjects` holds scene events back by the same 100 ms as the arm. (4) The heartbeat-vs-reset race: `_on_sim_workflow_finished` clears `on_workflow` BEFORE resetting, so the flag that "protected" the heartbeat never closed the window in which it could read the old pose and pin it over HOME at 2 Hz. One `_sim_pub_lock` over every `/sim/*` publish does; a test forces the exact interleaving and fails on the old code.

**Found by the tests, not by review.** A flaky twin test (a real animation frame had to land inside a 100 ms window) was made deterministic by owning `performance.now()` — and the flake itself had exposed a real defect: with the 1 mrad render dead-band a blend could end a fraction of a milliradian short of the final sample and rest there. The settled pose now lands exactly. The same pass corrected a comment that credited the dead-band with filtering encoder noise; one tick is 1.53 mrad, above it.

**Then three independent verifiers took it apart, and six things came back.** They confirmed the core (no deadlock; `cancel()` atomic under a 24k-emit two-thread stress; the interpolator's invariants unbroken over 1.68M fuzzed frames; the golden fixture untouched) — and found: (1) the end-of-run reset was being DRAWN as a five-or-six-frame sweep, because a reset landing ~100 ms after a motionless tail is under the speed limit and blended; it is now published as a teleport (`_publish_sim_teleport` re-sends the shown pose 3 ms ahead of the jump), which is a wire contract with a test on each side; (2) per-waypoint world updates had started dragging a just-captured cube onto the gripper's own XY during a STATIONARY close (31.6 mm) — carry now needs the arm to have actually moved, which also restores byte-identical behaviour for every gripper-only segment; (3) the "Bahn" trail was filling ~6× faster because points come per drawn frame, so its cap went 4000 → 30 000, with a 15 ms gate and a single-vertex GPU upload; (4) the 100 ms scene delay was also delaying the run-START scene, so the twin showed the previous run's layout for that long — a new epoch is now delivered at once and stale ones dropped; (5) the reset's stamp was taken outside `_sim_pub_lock`, so the twin could drop HOME as out-of-order — stamps are now taken under the hold, with a bounded nudge for the one reorder that remains; (6) three tests did not fail when the code they covered was removed (the preemption flush, the render-clock clamp, the rebuilt-model re-apply) and one restated a node constant instead of reading it — all four are now mutation-checked. Two more fell out of that: rosbridge serves one rate per topic per browser, so the twin's 30 ms feed was shortening LeaderToggle's „arm has settled" test (it now evaluates on its own 150 ms step), and a `time_from_start` above `threading.TIMEOUT_MAX` would have killed the playback thread for the life of the node (the wait is sliced).

**Deliberately not changed:** the end-of-run reset JUMPS the arm to HOME rather than gliding (the existing „run over = back at the start" design — now published as a jump so it is drawn as one); scene events are aligned by a fixed delay, not by stamp. Both in `docs/KNOWN-ISSUES.md`.

### Unreleased, 2026-09-07 — „Umgebung starten" was itself a powered motion

The question that started this was a support question, not a design one: *why do the arms sometimes drive to home on „Umgebung starten" and sometimes not?* The answer was that there was never one behaviour to be inconsistent about. `entrypoint_omx.sh` Phase 3 had **three** mutually exclusive branches — quintic-sync onto the leader pose, a follower-only glide to HOME, or `[WARN] Could not read leader position — skipping sync` and no motion at all — `edu6_arm_node.main()` had a fourth (`start_boot_home`), and on a both-arms rig the leader's `joint_trajectory_command_broadcaster` spawned in Phase 1, so the follower began MIRRORING the leader from container boot. On an `omx_full` rig the follower therefore never homed; it glided to wherever gravity had left the limp leader, which is why it looked like homing on the days the leader happened to be folded up.

None of that needed a human present. The container came up, and a metre of powered arm moved next to a classroom.

**What shipped.** One gate, `EDUBOTICS_REQUIRE_ACTIVATION` (default 1), honoured in four layers, plus one new node. Nothing moves at boot; a student presses „Roboter aktivieren" on the Startseite and `activation_agent.py` runs `home → sync → teleop`, stopping after `home` on every follower-only and Feetech rig.

**The teleop half is structural, and that was the whole design problem.** Teleop is a *controller*, not a code path: while `joint_trajectory_command_broadcaster` is loaded it republishes the leader's pose at 100 Hz and the follower follows, and no flag anywhere in Python is consulted. Three approaches were rejected before the fourth. Reusing `/collision_flag` — which the upstream C++ broadcaster already honours with a skip-publish — would have conflated „not activated" with „collision" on a topic the collision monitor's 5 Hz watchdog owns. Patching that C++ ships **nothing**: it lives in the ROBOTIS base image's own `git clone`, so this repo's `open_manipulator/` tree is a reference copy the build never reads (a fact `docs/KNOWN-ISSUES.md` already recorded and this work confirmed the hard way). Spawning `--inactive` and switching later is two mechanisms where one does. What landed is the simplest thing that is also structural: the controller is left OUT of the boot spawner and spawned later by the same `ros2 run controller_manager spawner` command the launch file already runs, so before activation nothing publishes a command on `/leader/joint_trajectory` at all.

**The ORDER of the three steps is load-bearing and is the reason the sync leg survived.** „Drive to home, then start teleop" is what was asked for, but doing exactly that would spawn a 100 Hz publisher of the leader's pose while the follower sat at HOME — a `time_from_start = 0` step command into a 0.10 rad goal tolerance. `home → sync → teleop` is the only order that both homes the arm and starts teleop without a snap.

**Torque was NOT gated, and that is the one decision the request did not contain.** Both Feetech arms backdrive and the OMX follower is held only by servo torque, so an un-torqued arm does not wait politely for a student to log in — it falls. The gate stops MOTION and leaves POWER alone, which is the same call `start_boot_home`'s table-floor refusal already makes („the refusal LEAVES THE ARM TORQUED"). Concretely this is what forced `start_boot_home` to be SPLIT rather than merely skipped: `set_torque(True)` was only ever reachable from inside it, so gating the whole method would have booted every Feetech arm limp. `boot_energise()` is now what boot runs and `run_home()` is the glide, reachable from `/edu6/home` + the family-neutral `/edubotics/home_arm`; the composite `start_boot_home()` remains, byte-equivalent, as the rollback path.

**Three defects were found by review after the implementation was green, and the first one is the interesting one.** The gate has four readers in four languages — shell, a launch file, the driver, the agent — and three of them called `.strip()`. The shell did not. `config_generator.upsert_env_var` ALWAYS quotes what it writes, so a hand-set `EDUBOTICS_REQUIRE_ACTIVATION="0 "` reached the container verbatim and SPLIT them: the shell kept the gate on (no boot home) while the launch file turned it off (broadcaster back in the boot spawner) — teleop live at boot from an arbitrary power-up pose, i.e. **worse than either the old design or the new one**, with the Startseite showing a green „aktiv" pill because the agent read the same value as off. A one-variable rollback whose readers disagree is not a rollback. `TestGateParserLockstep` now runs all four parsers, extracted from the files themselves, over one value table. The other two: a re-home on a leader rig would have published onto the rail the live broadcaster owns at 100 Hz (overwritten in 10 ms, follower snaps back — the offer is now hidden and the agent refuses it in German), and a `[WARNUNG] home did not arrive` still ended in `STATE_ACTIVE`, i.e. a green pill over a blocked arm, which is precisely the claim the Startseite's own doctrine forbids.

**What was deliberately NOT fixed**, each with the reason written into `docs/KNOWN-ISSUES.md`: recording/inference/workflow are still not blocked on an un-activated rig (the server is unchanged); `leader_appears_active()` is now strictly conservative rather than exact, because narrowing a collision-gating predicate is an ask-first change; and the client-side fence against a re-home during a live hand-guide was evaluated and REJECTED — `selectCalibrationHasUnsolvedCaptures` latches and is only valid on the Roboter-Studio page, so wiring it into the Startseite would have killed the button permanently after one abandoned wizard.

**Rig gate A1 is open:** the deferred `spawner -c /leader/controller_manager` has never run on hardware. The controller's parameters come from the `/**:` wildcard YAML loaded into `control_node`, so it should be identical to the in-launch spawn — but that is an inference. Its failure mode is benign and reported: activation stops at the `teleop` step in German with the follower already homed and torqued.

### Unreleased, 2026-09-05 — the Startseite stops claiming things it cannot back up

The student Start tab was one card: a `camera-noise` background with scanlines and a vignette, a hardcoded „LIVE" pill, a hand-drawn SVG of a two-finger gantry, and one button. The audit that started this found ten defects, but three of them are the story, and they share a shape — **the page asserted facts it had no source for**.

**The dead page.** „Aufnahme starten" was the only control, disabled whenever `capabilities.recordable === false`. That is `omx_follower`, `edu6_studio` AND `edu1_studio` — three of the four shipped profiles, i.e. every follower-only kit and the entire Roboter-Studio line including both Feetech arms. A student on an Edu:1 opened the app to a page whose single button was permanently grey with nothing else on it. The fix was not a better button: the page now reports and does not dispatch, the rail is the navigation, and `HomePage.test.js` asserts the ABSENCE of a recording control across the same four capability fixtures the old suite used — so a future hero CTA has to be re-argued against `recordable` rather than quietly reintroduced.

**The robot had no name.** `display_name_de` („OMX – Voll", „Edu:1 – Roboter Studio") has existed in `robot_profiles.py` since the registry did, and `display_de`/`help_de` in the two setup wizards — but none of it was on the wire, so React rendered `robotProfile || robotType` verbatim and a 13-year-old read `omx_full`. The three keys (`display_de`, `help_de`, `camera_roles`) now ride `capabilities_json`, which is additive and safe on an old client by the validator's own written contract: `isValidCapabilities` checks only that the six booleans are present and boolean, and its comment says extras are tolerated on purpose. A JS table would have been cheaper today and a fourth copy of a registry that already exists three times; `test_german_identity_matches_the_gui_registry` fences the server's strings against the GUI's instead. One existing test had to change and the change is the interesting part: `test_caps_json_is_compact` asserted `' ' not in json`, which was a correct proxy for `separators=(',', ':')` only while every value was a number or a bare identifier. „OMX – Voll" has a space in it, so the assertion now round-trips through `json.dumps` and separately pins that the payload stays pure ASCII (`ensure_ascii` default) — the property the comment always claimed.

**The version was wrong, twice.** Hero and footer both printed `packageJson.version` — 0.9.0, the SPA's own, deliberately decoupled — labelled „EduBotics v…" while the product was at 2.17.0. A student reading it to a teacher read the wrong number. `utils/productVersion.js` takes it from the WebView's `?_v=<IMAGE_TAG>` cache-buster and returns **null** for `latest` or absent, so an unpinned rig prints nothing rather than a version that is not this one.

**„Nur echte Daten" turned out to be a load-bearing constraint, not a preference.** Four numbers would have been quietly wrong under the obvious implementation, and each was found by reading the API contract rather than the client:

* `datasets.episode_count` is NULLABLE, so `reduce((a, d) => a + (d.episode_count || 0), 0)` under-reports episodes with the confidence of a measurement. Sum only the non-null; „—" when not one is set.
* `GET /workflows` returns the caller's rows **plus the classroom's templates** (`list_workflows` concatenates them after dedup), so a raw `.length` credits a student with every template their teacher published. Filter on `owner_user_id` AND `!is_template` — either test alone lets one row through that the other stops.
* `/trainings/list` returns a workgroup's shared rows and `TrainingJob` carries **no owner id**, so trainings cannot be narrowed to one student on the client at all. `get_remaining_credits` deliberately returns the GROUP's pool for a group member. Both numbers are correct; presenting them unlabelled as personal was the lie, so the card says „Credits der Gruppe" and „in der Gruppe" when `workgroupId` is set.
* The calibration flags in Redux are hydrated by exactly ONE component — `CalibrationWizard.jsx` — so on the Start page they are all `false` until the student has opened Roboter Studio in this session. Reading them there would have rendered „0 von 3" about a rig nobody asked. The Health-Check calls `/calibration/status` once per connection and shows „—" until it answers.

That last one generalises into the rule the whole page is built on and `homeHealth.js` exists to enforce: **UNKNOWN is neither OK nor BAD**. A `|| 0` or `|| false` converts "we did not ask" into "we asked and the answer was none", which on this surface is a claim about a student's hardware that nobody checked. The Health-Check's verdict is DERIVED from its rows for the same reason — a summary pill maintained beside the list it summarises is a summary that eventually disagrees with it.

**The liveness signal moved, and the first design was wrong.** „Arm antwortet" started out reading `UrdfTwin`'s `hasJointData`, lifted out through a new callback prop. The twin is mounted only while the hero shows the 3D view, so the moment a student clicked „Kamera" the Health-Check reported „keine Gelenkdaten" — a claim about the ARM caused by a choice about the VIEW. It is now `hooks/useJointLiveness.js`, one 1 Hz subscription owned by the page and handed to both surfaces, three-state (`true` / `false` / `null`) for the same unknown-is-not-no reason; the `UrdfTwin` prop was reverted rather than shipped unused.

**Two constraints from CLAUDE.md were the real design pressure**, and both held. `UrdfTwin` stays `React.lazy` and mounts only while connected — Start is the DEFAULT page, so a plain import would have put three.js in the entry bundle the white-screen greps watch at five sites; measured after the change, the twin is a separate 651 kB chunk and the entry contains zero three.js markers. And the camera never auto-starts: at 5–8 Mbps per MJPEG stream, thirty students landing on a page that opens one is a different product. The view choice persists in `edubotics_home_view`, and `sessionScope.test.js` failed on it exactly as designed until it was classified — student-scoped, because inheriting „Kamera" would open that stream for someone who never asked.

**One bug the tests hid and the bundler caught.** `HealthCard` imported `useRosServiceCaller` as a default export; it is a named one. The test mocked it as `default:` too, so the suite was green against a module shape that does not exist — the production build failed on `MISSING_EXPORT`. The mock now mirrors the real module. Worth remembering as the general case: a hand-written mock is a second copy of an interface, and it can be wrong in the same direction as the code it is testing.

### Unreleased, 2026-09-05 — the Edu:1, and what a SECOND new arm taught about the first

`edu1_studio` („Edu:1") is a 5-DOF Feetech arm with a rotating two-blade claw, follower-only, Roboter Studio only — the fourth `ROBOT_PROFILES` entry. The interesting part of the work was not the arm; it was finding out which of the edu6 machinery generalised and which had quietly hardcoded "the second arm" as "the only other arm".

**The server needed no branching at all, and that is the headline.** Every runtime consumer already reads the `ArmProfile`: `resolve_geometry` keys on `ik.backend`, `path_guard` reads four per-arm geometry fields off ctx, `motion` reads `_n(ctx)` / `_roll_idx(ctx)` / `roll_from_joints`, `sim_arm` reads the three sim classifier fields. Adding an arm to the server was one new solver, one profile row, one box table, one catalog row and one config YAML — no `if profile_id ==` anywhere. That is what the DOF generalisation bought, and it is worth recording that it paid off, because the same generalisation is what made this change small enough to be reviewable.

**What did NOT generalise, in order of how much it would have hurt.**

*The prober could not tell the two Feetech arms apart.* edu6 and Edu:1 sit on the SAME Waveshare adapter: same VID:PID, same `/dev/serial/by-id` strings, and — because both mix STS3215 with STS3250 on the high-load shoulder and elbow — the same servo MODELS on ids 1..6. Every layer the scan uses to identify hardware is blind to the difference. The only fact that separates them is the bus LENGTH, so `identify_arm.py` now takes `--servos=N` and proves it EXACTLY: contiguous ids from 1 must answer up to N, and id N+1 must not. Pinging one id past the longest supported arm is what makes "exactly N" provable at all; a subset check would have called an Edu:1 an edu6 and booted the wrong joint names, limits and HOME against it. One ambiguity is irreducible and the German sentence owns it rather than hiding it: six answering servos are a healthy Edu:1 OR an edu6 whose gripper servo has dropped off the chain, and those are the same six servos. The notice names the likely reading first and the cable check second.

*"The other family" stopped being a well-defined phrase.* Both scan twins computed `other = "edu6" if family != "edu6" else "omx"` and picked between two German constants. With three families that is not a question with an answer, so the pairs became an explicit `_CROSS_NOTICES` table keyed `(found, selected)`. The USB-presence path additionally cannot name WHICH EduBotics arm it saw — it only has VID:PID — so its two sentences are now family-generic. That is a small regression in specificity and the right call: naming „EduBotics 6-Achs" there, as the text did while it was the only Feetech arm, would be a coin flip presented to a student as a fact.

*Width stopped identifying an arm.* Migration 035's header had already argued that "length alone cannot distinguish a 5-DOF arm with extra channels from a 6-DOF arm". The Edu:1 makes it concrete in the plainest way: five arm joints, so Contract-B width 5+2 = 7 — exactly the OMX's. `workflow_trajectories.robot_profile` (widened by migration 039) is now the ONLY thing separating an OMX recording from an Edu:1 one, on the cloud validator and on the React replay gate alike. The map from profile to width must never be "simplified" into a lookup keyed on point length.

*Two module-level constants were sized off the edu6 by accident.* `arm_geometry._SELF_PAIRS` was computed once from `len(EDU6_LINK_BOXES)`; against a 6-link table it would have indexed past the end of the corner list. It became `_self_pairs(n)` and lives on the instance. In the driver's geometry copy, `link_frames` / `lowest_z` / `swept_lowest_z` all had a literal `6` for the joint count and a literal `[:6]` slice in the boot-home pre-check — 5 joints is a full pose on one arm and a short one on the other, so the length check had to follow the spec.

**One driver, deliberately, and the file keeps its edu6 name.** `edu6_arm_node.py` already iterated `SERVO_IDS` / `JOINT_LIMITS_RAD` / `JOINT_SIGNS` everywhere, so a second arm is a spec block, not a second implementation — which matters because that file carries all three torque-on wrap guards and duplicating 2200 lines of safety path is not a maintenance cost anyone would actually pay. The edu6 constants stay plain literals under their historic names: the deps-free suite executes module-level assignments in file order and never runs the `if IS_EDU1:` block, and `test_edu6_geometry.py` `literal_eval`s `HOME_JOINTS_RAD` — a table lookup breaks both. Two orderings are load-bearing and both are AST-tested: the override must sit ABOVE `JOINT_SIGNS = _parse_signs(...)` (that parser reads `SERVO_IDS` and `_DEFAULT_SIGNS` at call time), and `N_ARM_JOINTS` must be derived from `JOINT_NAMES` rather than restated. The filename is a known lie, written down in the module docstring: renaming costs five reference sites in a path that is still mid rig-validation, and buys a nicer name.

**Three geometry findings worth keeping.**

The CAD export rounds every right angle in its LIMITS to two decimals (1.57, 3.14) while writing its ORIGINS at four. On joint5 that is not cosmetic: joint5 is the jaw-roll axis, its window IS the jaw-fold window, and a required roll of exactly ±90° — a cube sitting square-on to the arm's own bearing, which is common — fell 0.0008 rad outside BOTH folded twins and was refused as unreachable. The shipped URDF restores the four-decimal values and the header enumerates the four SEMANTIC differences from the raw export — and, after the review, the three non-semantic ones it had missed: the header comment, two inline comments, and CRLF → LF. That last is not cosmetic in a git sense: it is why an un-normalised `diff` against the export reports 1065 changed lines where the real figure is 113, i.e. it defeats the "a future re-export still diffs cleanly against it" hope the header ends on. 0.0008 rad is half a servo tick; nothing physical changes, the arithmetic just stops rejecting its own design intent.

`_FK_TOL_M` had to be **1e-5**, not the edu6's 1e-6, and finding out why was worth the detour. The rounded right angles leave the chain planar only to ~1.5 µm while the closed form assumes it is planar exactly, so every solve carried a ~3 µm residual and at 1e-6 the solver rejected the ENTIRE workspace — which presents as "this arm cannot reach anything", not as a tolerance problem.

The jaw fold is **mandatory** on this arm rather than an optimisation. joint5 spans ±90° and a tag presents any yaw in 360°, so without folding half of all tag orientations simply return `None`. It is legitimate because the two blades are mirror images — but the first pass got the AXIS wrong, and the correction is instructive. The claw's own centreline sits **0.800 mm off the roll axis**, so "mirror-symmetric about the roll axis to ≤0.46 mm" was measuring one axis and being read as the other. Re-measured with exact point-to-triangle distances over the contacting (first-hit inner) surfaces: **≤0.52 mm about the centreline, ≤1.74 mm about the roll axis, 5.76 mm whole-mesh** — the last still correctly attributed to the servo-horn boss, which sits at z_ee 12.7…26.6 mm and never touches an object. The old figure came from comparing the two inner faces' `|y_ee|` at matched `z_ee`, a metric that reads only `|y|` and `z` and is therefore structurally blind to an x offset: translating one blade a full METRE along `x_ee` leaves it bit-for-bit unchanged. It also has no stable value — 0.03 to 0.80 mm depending purely on the z-binning. **The practical consequence is 1.600 mm**: the modelled TCP is on the roll axis, the physical fingertip is 0.800 mm off it, so the two folded twins seat an object 1.6 mm apart along the jaw WIDTH (the blade is 48.5 mm wide there, so it is a seating bias, not a miss). The fold's BEHAVIOUR was never in doubt and is now measured too: over 20 000 poses the folded twin's jaw azimuth matches the unfolded one's to 0.0 rad exactly mod π, and the roll contract holds to 7.2e-6 rad.

**HOME was chosen by measurement, not by eye.** Four candidates were scored on joint-limit margin, plan-radius footprint, table and self clearance, and — the one that actually decided it — the fraction of random limp-collapse start poses whose straight glide to HOME drives a link below the table. The winner `(0, 0.64, 1.48, 0.90, 0)` sits 0.640 rad clear of the nearest limit against 0.049 rad for the best tool-down pose, keeps the arm inside a 148 mm plan radius so it does not stand in the scene camera's view, and refuses 1/1200 glides against 5/1200.

**A student-facing defect the arm introduced, and the shape of its fix.** The touch-off defines the table height by FK'ing to the point the student presses on the desk, and the FK model puts the TCP at the CLOSED fingertip. On a ROTATING claw that point swings back as the jaws open — 86.25 mm below the tool frame closed, 68.8 mm at 0.9 rad — so a touch-off taught with the claw open measures the table ~17 mm too low and every later grasp inherits it. Nothing can guard it: the readback is a legal pose. So it is an instruction, and rather than a hardcoded asset-id check in the wizard it rides an additive `tool_tip_tracks_gripper` capability, sent ONLY when true, which keeps every parallel-jaw arm's manifest byte-identical and makes the next rotating-claw arm a flag rather than a second special case.

**A live edu6 bug the Edu:1 walked into, and it is the best argument for adding the arm.** The touch-off gates every tap on the angle between the tool axis and straight-down (12°), and it read that axis as FK rotation **column 0**. That is the OMX's frame convention. The edu6 points its tool along local −z and the Edu:1 along +z, so on both the gate measured **90°** and rejected every correct vertical tap with „Greifer steht schräg (90°)" — and with no touch-off there is no `z_table`, so every grasp afterwards refuses in German too. Nobody had reached the touch-off on an edu6 yet, so it had never been seen. The axis now comes from the solver (`ik.approach_axis_local`), which is the same "one owner for the frame convention" rule `link_frames` and `roll_from_joints` already follow; all three arms measure 0.0° at a strictly vertical pose. An absent or unusable provider falls back to the OMX +x, i.e. to exactly the old behaviour, and `test_touch_off_approach_axis.py` pins both the per-solver declarations and what the naive column would still return.

**The adversarial review afterwards, and what it says about where a new arm actually breaks things.** Fourteen findings, and the interesting split is that the SERVER — the layer everyone worries about — produced none of them. They clustered in three places, all of them "a place that had only ever seen one of a thing".

*The bench tool was the worst of them, and it was invisible for a structural reason.* `apply_arm_spec` rebound two module globals and everything else in `provision()` stayed an edu6 literal: the record's `profile_id`, the identity-gate product name, and both servo COUNTS in the German progress lines. `profile_id` is the serious one, because `persist` upserts the record as ONE jsonb blob into a table whose schema is `(arm_serial, record, timestamps)` — so that field is the only machine-readable family tag in the entire artifact, local file and Supabase row alike, and every Edu:1 ever provisioned would have claimed to be a 6-axis arm. The fix is the shape rather than the value: `provision()` now REQUIRES the spec as an argument and asserts it agrees with the rebound globals, so the third arm cannot half-migrate the way the second one did. Why nobody caught it: `tools/` is linted by NOTHING — the `ci.yml` transliteration grep lists four directories and `tools/` is not one of them, and `german_detail_lint.py`'s AST scopes are cloud-API + pi_agent — AND the tool had no test of its `--arm edu1` path at all. A test now runs the shipped lint's own pattern over every string literal in the file; widening the workflow's own path list is an owner call, since CLAUDE.md puts CI config under "ask first".

*The prober grew a fraction greater than one.* `feetech_bus_length` walks one id PAST the longest supported arm — that extra ping is exactly what makes "exactly N" provable — so the count it returns can EXCEED the selected arm's length. Folded into `partial:N` the host rendered „Nur 8 von 7 Servos antworten": a nonsense sentence telling a student to re-seat cables on a bus that has too MANY devices. Rejecting an 8-device bus is right (the old prober accepted it as a healthy edu6, which is worse), so only the diagnosis was wrong, and the fix is a token of its own — `bus_too_long:N`, with N documented as a FLOOR because the walk stops. The neighbouring case is subtler: `partial:N` with N ≥ the selected length cannot happen with the current prober at all, so observing it PROVES the in-container image is older than the host — a real field path, because pinning `EDUBOTICS_IMAGE_TAG` is a documented rollback. It gets „das Abbild ist älter als die Software" rather than „Nur 6 von 6 Servos antworten", which is what the old wording produced for a completely healthy Edu:1.

*And the same stale image made the host accept the wrong arm.* The follower slot was claimed on `role in _FAMILY_SERVO_COUNT` — any Feetech family name, not the SELECTED one. Unreachable through the current prober, reachable through an image pin plus the deliberate stdout-verdict-wins contract, and the consequence is the whole stack coming up against the wrong servo bus. It is now a refusal worded by the same `_CROSS_NOTICES` table.

*Four test enumerations had silently stopped covering everything they claimed to.* Three hardcoded `("omx_full", "omx_follower", "edu6_studio")` tuples in `pi_agent/tests/test_lifecycle.py` (one inside a test literally named `..._on_every_profile`, under a docstring promising that "widening or narrowing the allowlist anywhere fails here"), two `@pytest.mark.parametrize` triples in `test_sim_reset_contract.py`, and three separate lists across the two `SystemPage` test files — including the dropdown-label assertion, which meant the Pi's ONLY repair surface could have stopped offering the new profile with the suite green. All of them now derive from the registry. The camera-role grid's "the delta is exactly one cell" assertion became "exactly the two Feetech cells", stated absolutely and sorted, and the Edu:1 half of that refusal — `gripper` on an arm whose config YAML declares one camera topic, the failure mode that reports START SUCCESS and surfaces later as an empty Roboter Studio — had no test on either side.

*Migration 039's whole reason for existing was unfenced.* `TRAJECTORY_ROBOT_PROFILES` appeared in no test anywhere, and React's cross-profile replay tests used only `omx_f ↔ edu6_studio` — the pair whose WIDTHS differ, so every one of them would still have passed with `trajectoryMatchesRig` deleted. The pair that needs the tag, `edu1_studio ↔ omx_f`, was untested on both sides; both now are, and the cloud side states it as a property (the SAME payload validates under both tags, so the width check provably cannot separate them).

*And the rollback could half-apply under the emergency path the docs sanction.* 039's rollback refuses when edu1-tagged rows exist, and CLAUDE.md sanctions a bare `psql -f rollback/NNN_*.sql`. Without `ON_ERROR_STOP` psql PRINTS the RAISE and carries on: measured on postgres:15, the four-statement form dropped the constraint, re-added the narrowed one NOT VALID, failed the VALIDATE and left an UNVALIDATED narrowed constraint that rejects every new edu1 write — precisely the state the refusal exists to prevent. It is now one `DO` block, which is one statement in its own implicit transaction; that is stronger than a leading `\set ON_ERROR_STOP on`, which would fix psql and break every other client. 035/036/038 keep the four-statement shape deliberately: none of them has a refusal gate, so none can half-apply this way.

**What did NOT move, and it was proven by execution rather than by reading.** The claim "the three pre-existing profiles are unchanged" is only worth making if it is measured, so it was: a probe that exercises 30 dimensions per profile — profile resolution, `capabilities_json`, a 136-target IK solve/FK sweep, the box model's floor and self clearances, the object catalog, the path_guard geometry constants and the velocity floor — was run against `git archive HEAD` and against the working tree and reports **0 differences** for `omx_full`, `omx_follower` and `edu6_studio`. The driver was checked the same way and it had to be done in a CONTAINER: the deps-free suite reads those constants by AST and therefore never executes the `if IS_EDU1:` override at all, so `ros:jazzy-ros-base` under each `EDUBOTICS_ROBOT_TYPE` is the only place the override is real. 11 keys including every EEPROM position window and the boot-home floor decision, 0 differences on edu6. **The SCAN path is the exception and is written up in `docs/KNOWN-ISSUES.md`**: four things an edu6 rig will notice changed, all improvements, none of them covered by "the server needed no branching".

Suites after the review pass: `robotis_ai_setup` **1345** OK(skipped=9), `pi_agent` **587** OK, `physical_ai_server` pytest **1004 passed / 4 skipped**, `cloud_training_api` **288** OK, `jetson_agent` **30** OK, React **58 files / 622 tests**, eslint clean, all nine `.github/scripts` validators green, shellcheck clean on the eight shipped scripts, `docker compose config` green on all five composes (student, student+gpu, opi, the shipped pi_agent twin, Jetson) and the twin `cmp`s identical.

**Scope, stated plainly.** Nothing here is hardware-validated. Rig gates E1-E8 in `docs/KNOWN-ISSUES.md` name every assumed physical fact — servo ids, the USB bridge, joint signs, EEPROM provisioning, the grasp numbers, HOME, the jaw convention, the touch-off — and each is one env knob, one catalog edit or one bench run away from being settled.

### Unreleased, 2026-09-01 — four more pieces of Roboter-Studio state that only ever advanced

An adversarial audit went looking for more of the shape the same day's black-pane and stale-simulator fixes had: **server-pushed state that latches and is never retired when the thing producing it ends.** It found five candidates in `workshopSlice`. Four were real and are fixed; the fifth was real in its slice half and WRONG in its conclusion, and is written up here because the wrong half is the more interesting one.

**`detections` — corrected claim.** The audit said "never cleared anywhere". It is: `useRosTopicSubscription`'s `/workflow/status` handler dispatches an EMPTY list on purpose, with a comment saying why, so a finished perception block stops painting boxes mid-run. The accurate statement is that it has **no clear that survives the status stream ending**. After a terminal `error` phase, a rosbridge drop, or a `reload: false` sign-out, the last box set stays on screen — and it is drawn over an MJPEG stream served by web_video_server, which keeps moving whatever ROS is doing, so the boxes look live rather than frozen. Worse than the report: `CameraFeedOverlay` is mounted by `IntrinsicCalibStep` and `HandEyeCalibStep` as well, so a dead run's boxes left Roboter Studio entirely and turned up over the calibration wizard's own feed. The clear goes in `setRunState`'s TERMINAL branch, which is the producing event's end. It must NOT go in the `'running'` branch: that branch runs on every per-block tick, so a clear there would blank the live overlay several times a second — pinned by its own test.

**`workflowError`.** `RunControls::handleStart` opens by clearing three pieces of previous-run state — `log`, `variables`, `debuggerWarnings` — and skipped the fourth, which is the only one the student SEES: a red `role="alert"` that also force-opens the Protokoll drawer. The server sends no further `WorkflowStatus` after the terminal `error` phase, so nothing retired it until the NEXT run's first tick. The clear is placed with the other three and deliberately BEFORE the service call rather than on the closing `setRunState('running')`, because every abort path in that handler — empty program, leader still on, unsaved workflow with a replay block, a missing trajectory, a refused `/workflow/start` — `return`s above it. Those aborts are exactly when a student presses Start again after a failure, i.e. the case where the stale alert is most confusing.

**`breakpoints`.** `clearBreakpoints` has exactly one dispatcher in `src/` — the „Alle entfernen" button. Switching workflows left the previous program's Blockly ids in place, and they are ids: `BreakpointList` renders each through a `blockLabel` that falls back to the raw id when `getBlockById` misses, so the student sees UUIDs with red dots that they cannot alt-click off, and `handleStart` pushes them to `/workflow/set_breakpoints` before every run. The fix went into the `setSelectedWorkflowId` REDUCER rather than `WorkshopPage::handlePickWorkflow`, because that handler is one of THREE dispatchers and a fourth added later would silently miss. The guard is `prev && prev !== next`, and both halves are load-bearing: requiring a previous id is what keeps the save-an-unsaved-workflow path (`null → id`, from `handleSave` and `GalleryTab`) from discarding breakpoints the student had just set on the very blocks they saved — there the document is unchanged and only its identity is new — and requiring a different id keeps re-picking the already-open workflow a no-op. The naive unconditional clear is itself mutation-tested, and it kills both of those tests.

**`runState` / `phase` / `progress` / `paused`, and why they were reachable at all.** The `signedOut` handler cleared `currentBlockId` and nothing else of the run. That looks harmless until you read `utils/signOut::logoutBlockReason`, whose FIRST line returns `null` — sign-out permitted — when `robotLinkLive` is false. A dead rosbridge is precisely the state in which nothing can clear these, because every writer is a topic handler. So the one sign-out path that a dropped link enables was the one that could hand the next student `runState: 'running'`: `selectWorkflowRunning()` true, so THEIR „Abmelden" is blocked citing a program they never started; `RunControls` showing Stop instead of Start; `SimScene` gated as though a run were in flight. `detections` and `sensorSnapshot` joined the same handler — the previous student's perception boxes and their arm's joint angles, neither storage-backed, so the `sessionScope.test.js` key scan is blind to both by construction.

`sensorSnapshot` needed one extra care. Its reducer is a SHALLOW MERGE that stamps `ts: Date.now()` unconditionally, so dispatching an empty payload as a "clear" would refresh the staleness clock while keeping every stale value. The reset therefore ASSIGNS a fresh object from a new `emptySensorSnapshot()` factory — spelled once, used by `initialState` too — at `ts: 0`, because `SensorPanel` reads a non-zero `ts` as "data arrived". A mutant that stamps `Date.now()` there is caught.

**The claim that was wrong, and the fix that was therefore NOT made.** The audit called `SensorPanel`'s staleness banner "structurally unreachable", reasoning that the file has no effect and no timer so its only re-render driver is the 5 Hz write that has just stopped. The premises are right and the conclusion is not: nothing between `SensorPanel` and `WorkshopPage` is memoized, `WorkshopPage` subscribes to `heartbeatStatus`, and `useHeartbeatWatchdog` dispatches on the `connected → timeout → disconnected` transitions — so on the exact rosbridge-death scenario the banner does paint. The real defect is narrower and different: `_sensor_snapshot_timer_callback` returns early unless `on_workflow`, so the feed stops after EVERY normal run, and the panel then shows convincing frozen joint angles with a warning that appears only if something unrelated happens to re-render. Non-determinism, not unreachability.

That one is **deliberately left**, and the reason is the German string. Making the banner deterministic with a 1 s tick would fire „Sensoren-Daten veraltet — Verbindung zum Server prüfen." after every ordinary run, when the connection is fine and the server has simply stopped publishing — a misdiagnosis shipped thirty times a lesson, which is worse than the intermittent warning it replaces. Gating it on `selectWorkflowRunning` instead would make the remaining banner truthful but narrows a student-facing warning on my own judgement. Either is a wording/product decision, so the cross-student half was fixed (sign-out clears the snapshot) and the in-session half was written down in `CLAUDE.md` as a deliberate non-fix with both candidate shapes named.

**Testing.** Every fix has a test that was mutation-proven: eight mutants — the terminal clear removed, `clearWorkflowError` made a no-op, the `handleStart` dispatch deleted, the breakpoint guard removed AND the naive unconditional version, the sign-out run flags removed, the sign-out `detections`/`sensorSnapshot` removed, and `ts: 0` replaced by `Date.now()` — each ran red against the intended assertion with no syntax breakage, and every production file was restored byte-exactly afterwards. The sign-out half is asserted in `signOut.test.js` against the REAL root reducer rather than in a slice test, because `sessionScope.test.js`'s slice sweep checks only that a file CONTAINS an `addCase(signedOut` and can never see which fields the handler forgot — which is the same blind spot that let `workshop` keep `unsavedBlocklyJson` through two earlier review rounds.

### Unreleased, 2026-09-01 — the setup wizard knew the robot type in nine places and drew it in two

An audit of the Windows tkinter wizard, asked for as a visual pass, turned up a structural fact underneath the visuals: `constants.py::ROBOT_PROFILES` is consulted at nine sites in `gui_app.py`, and eight of them gate BEHAVIOUR — which arm family to scan for, whether a `LEADER_PORT` is required, whether the `:8769` bridge starts. Only `_apply_robot_type_labels` and one line of `_on_cameras_changed` changed what was DRAWN. The profile was a strong concept in the logic and almost absent from the surface, so the form rendered as though every rig had a leader arm and two cameras.

**The headline defect was a success path that reports a failure.** `_scan_arms._do_scan` wrote `leader_status_var` and logged „Leader-Arm nicht gefunden." UNCONDITIONALLY, above the profile-aware success branch that follows. So on `omx_follower` and `edu6_studio` a scan that worked perfectly painted „Nicht gefunden" in Schritt A and put a FEHLER-flavoured line in the Protokoll, while the status bar underneath said „Follower-Arm gefunden!". The same file already knew better: `_try_rehydrate_arms` guards the identical write with `if leader is not None:` and its test asserts `leader_status == []` for a leader-less rehydrate. The scan path never got the guard, and nothing caught it because `test_gui_robot_type.py` stubs `leader_status_var.set` as a no-op — a mutation to `"MUTATED"` left the whole suite green.

**Schritt A now disappears on a leader-less profile, and that reverses a decision this repo had recorded.** `CLAUDE.md` scoped the singular card to the Pi and said in terms that "The GUI stays plural everywhere". The rationale it recorded for the Pi — a permanently empty „Leader —" made a Roboter-Studio kit look half-broken — applied verbatim to Windows, where it was worse: the ONE button the student must press lived inside a frame titled „Schritt A: Leader-Arm (für diesen Typ nicht nötig)". Owner call, taken deliberately, and `CLAUDE.md` was rewritten in the same change from "deliberate divergence, do not re-sync" to "both platforms go singular", because that file's own rule is that it may not disagree with the code. `omx_full` is byte-unchanged. The mechanism is TWO scan buttons rather than one: a tkinter widget cannot be re-parented, so the second lives in the arm frame, exactly one is packed at a time, and `_scan_arms` disables BOTH — a stale enabled twin is two workers racing the same `/dev/serial` ports. What did NOT change is `ARM_FAMILY_MISMATCH_DE`, still plural and still byte-equal to the Pi's copy: it is a rare error path, the Pi shows the same plural sentence on the same profiles, and the cross-platform pin is worth more than the wording.

**Two camera-role labels sixty pixels apart disagreed, and the interesting one was silent.** `_on_cameras_changed` correctly assigned the profile's `camera_roles[0]` to a lone camera — `scene` on both follower-only profiles — and printed a green „Szenen-Kamera: …"; `_start_camera_previews` then drew the preview holder directly beneath it with a hardcoded „Rolle: Greifer", under a comment ("role is fixed (Greifer)") that had been true before the profile registry existed. That one is merely a contradiction the student can see. The one they cannot see is `edu6_studio`, which declares `camera_roles=('scene',)`: the two-camera branch hardcoded `gripper`, the picker offered both roles on every profile, and `generate_env_file` validated only that a role was one of the two names that exist AT ALL. Proven end-to-end with a real `docker compose config` (Docker 29.4.3) against a generated `.env`: the healthcheck greps `/${CAMERA_NAME_1}/image_raw/compressed` — **the very topic the student's own role name causes the bridge to publish** — so it goes GREEN, „Umgebung starten" reports success, and the server, subscribed only to `/scene/…` per `edu6_studio_config.yaml`, never receives a frame. The failure surfaces minutes later as an empty Roboter Studio. Both halves are fenced now (picker filter + a German raise in the generator), which closes the twin divergence `CLAUDE.md` had named "known, accepted, unguarded". The generator fence sits AFTER the existing name check on purpose, so a bogus role still gets the message that says what a role IS.

**The silent path into that `.env` was a stale role, not a wrong pick.** `_on_robot_type_changed` never touched the cameras, so a role assigned under the previous profile survived a Robotertyp switch untouched — no re-derive, no warning. That is how a correctly-assigned `gripper` becomes an illegal one without anybody choosing it.

**What actually produced the fix shapes was mutation testing, not reading.** Eighteen mutations were run in a throwaway worktree to establish what the 1160-test suite catches. The result that mattered: **four separate shapes of the try/finally guard fail** — moving `_do_scan`'s body to a sibling method, renaming the nested function, re-indenting the body in place, and guarding the thread target while leaving the in-body reset trio all break `test_shutdown_teardown.py`, which reads `gui_app.py` as text and AST and counts button-state calls. The shape that passes guards the thread TARGET and deletes the in-body resets. It also confirmed the reverse: five student-visible strings, including „Nicht gefunden" and „Rolle: Greifer", could be mutated to nonsense with the suite fully green — which is why this pass added 128 tests rather than only fixes.

**Three defects only appeared because the GUI was rendered rather than reasoned about.** A headless Tk harness drove the real `EduBoticsApp` through all three profiles. The Protokoll's new copy/save buttons **collapsed to 1×1 px** when packed after the text widget, because the form overflows its own window and pack squeezes the last child — fixed with `side=tk.BOTTOM` packed first. The atomic preflight block broke per-line colouring, so `_log` tags per line. And `OSError(28)` leaked `[Errno 28] No space left on device` into the German update modal, because in Python 3 **`IOError` IS `OSError`**, so the authored-German-reason check could not tell an authored message from an errno string — hence a dedicated `DownloadVerificationError`.

**The re-wrap needed a second pass, and its own test is what said so.** The helper paragraphs carried a fixed `wraplength=620` in a window whose `minsize` allows 640, with only a vertical scrollbar — clipped text with no way to reach it. The first cut re-wrapped them all to `canvas.width - 40`, which is right for a paragraph packed straight into the scroll container and 8 px too generous for one nested in a `ttk.LabelFrame(padding=10)`: measured, Schritt D's HuggingFace paragraph still asked for 589 px in a 581 px container. The test that caught it had been written in the same pass and reported as passing, because the render class is opt-in behind `EDUBOTICS_GUI_RENDER_TESTS=1` and the isolated run was never actually made — worth recording, because a test that fails behind an env var is worse than no test. `_hint_wrap_width` now measures each label's own left inset against the canvas and doubles it for the symmetric right side, which is correct at every nesting depth including ones added later; tuning the constant only moves which depth is wrong. Reading the inset from the CURRENT layout while handling the configure for the NEW one is sound because padding and border thicknesses are width-independent.

**The render class is opt-in for a measured reason**, not squeamishness: creating a Tk root, destroying it, then creating a second and calling `update()` **aborts the interpreter (SIGTRAP) on Tk 9.0/macOS**, so an import-time availability probe poisons the whole run. CI has no display either way. This is what moved the suite's documented shape from `OK (skipped=6)` to `OK (skipped=9)`.

Everything else in the pass is ordinary: one `theme.py` (`Primary.TButton` on „Umgebung starten", `Danger.TButton` on the irreversible „Daten zurücksetzen", which had been visually identical), per-step status colouring driven by a StringVar trace rather than by each write site, one severity vocabulary in the Protokoll with colour tags, `Version <APP_VERSION>` as a label — **never in the window title**, because `_focus_existing_window` matches `FindWindowW(None, "EduBotics")` exactly and the WebView2 child shares that title, so a title change silently breaks single-instance focus (pinned by a new lockstep test). `CameraBridge.status()` had zero production callers, so five authored German camera-health strings rendered nowhere and a camera dying mid-lesson was completely silent; a 3 s read-only poll now logs on transition.

**Still owed, and recorded in `docs/KNOWN-ISSUES.md`:** the form is 1148 px tall on `omx_full` in a 700×830 window, so the scroll container is load-bearing always, not only on small screens — three options are assessed there, cheapest first. DPI awareness was NOT touched: `gui/build.spec`'s `EXE(...)` sets no `manifest=` and CI installs `pyinstaller` unpinned, so the current behaviour is whatever the latest PyInstaller emits on release day and nobody has measured it on Windows. `tk scaling` is applied CONDITIONALLY on the process actually being DPI-aware at runtime — correct when a manifest is present, a clean no-op when not, rather than large text on top of a bitmap stretch. Two helper labels inside `camera_role_frame` keep a fixed `wraplength`: that frame is destroyed and rebuilt on every camera-selection change, so registering them means leaking dead references or pruning on every resize.

### Unreleased, 2026-09-01 — a 3D pane that only painted when you touched it, and a simulator that never let go of the last run

Two reports from the same session — „das Modell lädt nicht, es steht Wartet auf Gelenkdaten, erst wenn ich klicke erscheint es" and „nach Stopp ist die Simulation stale, ich kann die Objekte nicht mehr bearbeiten" — turned out to be two different bugs with the same shape: **a piece of state that only advances when something else happens to poke it.**

**1. The arm was invisible because urdf-loader hands you the robot before the meshes exist.** `UrdfTwin` paints ON DEMAND — `renderer.render` runs only when `needsRender` is set, and `OrbitControls.update()` returns false at rest, so an idle scene costs nothing. Every render request was correctly wired: the joint subscription, the object diff, the zone layer, the path trail, the reach ring, the resize observer. Every one except the loader. `URDFLoader.load()` calls its `onComplete` on the line after `this.parse(data)` returns (URDFLoader.js:113-116), and `parse()` only KICKS OFF the mesh loads — our `loadMeshCb` resolves each STL through `STLLoader.load`, an async fetch. So `onComplete` fires with an EMPTY skeleton, its `needsRender = true` is consumed by the very next animation frame painting nothing, and the STLs then land with nothing marking the frame dirty again — 8 files / 5.4 MB for the OMX and 10 / 6.2 MB for edu6 (whose 20 `<mesh>` tags are 10 visual + 10 collision, and `urdf-loader` ships `parseCollision = false`). This is not a race that a fast machine wins: the STL callback is always at least a task later than `onComplete`.

Everywhere else the bug was invisible because something else pumped renders. The Aufnahme and dock twins get `/joint_states` at 10 Hz, so they repaint within 100 ms of the meshes landing and nobody ever noticed. **The SIM twin is where it is terminal**, and that took a second defect to be complete: `/sim/joint_states` did not EXIST until the first simulation run — `_ensure_sim_publisher()` had exactly one caller, `_get_or_create_sim_workflow_manager()` — and `_last_sim_joints` started `None`, so the 0.5 s idle republish returned early. No joint stream, no render pump, no arm. „Wartet auf Gelenkdaten" was telling the truth; the black pane beside it was not. Clicking the canvas nudged OrbitControls into a `change` event, or a toolbar button re-ran an effect that called `requestRenderRef` — either one painted the arm that had been sitting in the scene graph all along.

Two more consequences fell out of the same line — and the first is not what the first draft of this entry said, which is why it is worth writing down. I claimed `frameRobot()` hit its own `box.isEmpty()` early return so the camera never framed the arm. **True for edu6 only.** `omx_f.urdf` declares a 1 cm red `<box>` on `end_effector_link`, a PRIMITIVE that exists from parse time, so on the OMX the `Box3` was NOT empty and `frameRobot` framed *that*: `maxDim` 0.0100 against a true 0.3779, a **37.8× over-zoom**. Captured in a real Chromium via a `PerspectiveCamera.updateProjectionMatrix` hook — `far: 1` at t=1513 ms pre-fix, `far: 37.788` at t=2971 ms post-fix. The measured pre-fix OMX pane is therefore not a black pane, it is **a giant red cube filling the frame**; the black pane is the edu6 case. Framing before the geometry exists is not a harmless no-op, so `onComplete` now frames nothing at all and `loadingManager.onLoad` is the sole framing pass. The second consequence stands: the `showShadows` traverse visited a robot with no meshes, so **the robot never cast a shadow** in the sim stage despite `SimStage` passing `showShadows` as a literal `true`.

Making `onLoad` the only framing pass introduced a new question the pre-fix code never had to answer: it fires LATE, and the per-mesh invalidation now makes the arm visible *during* the load, so a student on a slow link can orbit and then be snapped back to default framing. Demonstrated by holding all 8 STLs at the network layer, orbiting, then releasing. The re-frame therefore yields to `OrbitControls`' `'start'` event — pointer-down, an unambiguous gesture. `'change'` would have been the wrong signal: `frameRobot`'s own `controls.update()` dispatches one.

The fix is one shared `THREE.LoadingManager` across `URDFLoader` and `STLLoader`, whose `onLoad` — the first moment every tracked item, the URDF text and every STL, has ended — re-frames, re-marks the casters and dirties the frame. `loadMeshCb` additionally dirties per mesh, so the arm paints progressively rather than in one jump, and so the guarantee survives a future mesh loader the manager does not track. The two calls in `onComplete` are deliberately KEPT and annotated: they are the correct thing for a synchronously-resolving loader, and the manager repeat is what makes them true in production. Server-side, `_ensure_sim_publisher()` + a new `_seed_sim_rest_pose()` now run at boot, so the virtual arm shows up standing at its Grundstellung and the twin has a 2 Hz heartbeat before anything is ever run.

**Why no test caught it:** `UrdfTwin.test.jsx` mocked `URDFLoader` as a loader that synchronously hands back a finished robot and never called `loadMeshCb` at all, so the entire async-mesh path — the only path production takes — was unexecuted. The mock now models the real two-phase load (item-counting `LoadingManager` included) and the STL mock RECORDS instead of resolving, so each test lands the geometry itself. One of the tests first proves the render loop is genuinely idle, because a test that only asserts "a render happened after the mesh landed" passes just as well against a loop that paints every frame. The mock declares **two** meshes, and that number is load-bearing: with one, finishing it also closes the last `LoadingManager` item, so `onLoad` alone satisfied every assertion and the per-mesh `needsRender` could be deleted with the whole suite still green (measured — it survived twelve mutants' worth of scrutiny before the count went to two).

**A third latch, in the same file, found while auditing for more of the same shape:** `hasJointData` had one setter and no false path, so a feed that died left the mesh frozen under a GREEN liveness dot — the pane asserting liveness over a stale picture. A 1 s watchdog now returns it to „Wartet auf Gelenkdaten …" after 3 s of silence.

**2. The simulator was stale because the server's world outlived the run that made it.** `/sim/objects` was introduced so the twin renders the SERVER's grasp rather than its own guess — the „Geister-Würfel" fix — and the React side believed it unconditionally. But `SimWorld` is only MEANINGFUL while a program is driving it: `_sim_idle_republish` re-broadcasts the last world with `force=True` every 0.5 s forever, and the world was only ever reset at the NEXT run start (`SimArm.set_objects`). `/workflow/stop` did not touch it at all. So after „Stopp" the 3D pane was pinned to wherever the run had left the cubes; dragging one in the 2D editor moved the square and the mesh snapped back within half a second (`UrdfTwin::simPosOf` prefers the server position over the placement), and a cube stopped mid-carry stayed glued to the gripper and could not be repositioned at all.

The fix is an authority rule, not a refresh: **between runs the EDITOR is the truth.** `SimScene` gates the server scene on `runState === 'running' || paused` (a debugger pause still holds `on_workflow`), so `simPositions` goes null the moment a run ends and the twin falls back to the placement coordinates exactly as it did before `/sim/objects` existed. Three branches, none interchangeable: not running clears the grasp; running with no server scene LEAVES the local geometric guess alone (that is the older-image path, and clearing there would delete its only grasp signal); running with a scene keeps the server winning. `handleEndEffector` gained a run gate of its own, because `/sim/joint_states` keeps idling at 2 Hz with the last commanded pose and an arm parked with a closed gripper could otherwise re-capture a cube the student had just dragged elsewhere — a grasp with no program behind it. `simSceneRef` deliberately keeps mirroring the RAW scene: it answers a CAPABILITY question ("does this image publish the topic?"), not an authority one.

Server-side the world now returns to a defined start state on every sim-run exit — `_on_sim_workflow_finished`, a sim-only hook because the shared `_on_workflow_finished` is handed only a phase and cannot tell which runtime exited — and on the stop callback's idle branch. Stop, finish and error all reset, deliberately: a simulator whose end state depends on HOW the program ended is one the student has to reason about, and the Protokoll already records what happened. The reset reads the pose back off `SimArm.get_joints()` rather than re-deriving it from the profile, because SimArm carries its own fallback HOME and a twin parked where the next run does not begin is the whole class of bug being fixed.

**„Simulator zurücksetzen"** is the explicit affordance, and it reuses `/workflow/stop` — a stop with no run in flight has no other meaning — so the reset needs no new `.srv`, no interfaces rebuild and no enum-parity churn. Its LOCAL half (drop the latched grasp) runs first and unconditionally: it is the half the student sees, it cannot fail, and it must not be hostage to a service call an older image, a dead rosbridge or a mid-pull container will not answer. On failure it says the simulator was reset locally rather than raising an error that implies nothing happened.

**It is disabled while a program runs, and the reason is a transition the first draft did not consider.** `/workflow/stop` resolves the ACTIVE manager, and on the Workshop page that can be the REAL one: `WorkshopPage`'s „Test im Simulator" toggle does not gate on a running real workflow — it never had to, because until this button existed nothing in the sim editor could reach the running program. Enabled, the button would halt a physical arm mid-program and then report „Simulator zurückgesetzt.": a true action described by a false sentence. Disabling it makes the refusal structural. The first draft also stopped the run on purpose and dispatched `setRunState`/`setPaused` to match `RunControls`; all of that is gone, and the editor no longer writes run state at all.

**Two server-side corrections came out of running the real node.** The stop callback also reset after `manager.stop()`, guarded by `not manager.is_running`, under a comment asserting that `stop()` had joined every thread so nothing could still be publishing. Both halves were false: `is_running` returns False the instant `_stop_event.is_set()`, which `stop()` sets BEFORE it joins, so the guard was a **tautology that could never be False**; and the joins are timeout-bounded (5.0 s daemon, 2.0 s per hat — the file's own zombie-hat `[WARNUNG]` exists for exactly that case), so `stop()` genuinely can return with the daemon alive. In the one case the guard was supposed to cover, it let the reset race a live publisher, whose next waypoint drove the virtual arm back off HOME with the idle republish then pinning that pose at 2 Hz. The whole second reset is gone; `_on_sim_workflow_finished` owns that path, which also removes a duplicate reset (epoch bumped twice per stop). And `_publish_sim_joint_state` now refuses a name/position length mismatch: the boot seed runs BEFORE `_init_robot_profile`, whose exception path downgrades `_arm_profile` to omx_full, so a degraded edu6 rig seeded a 7-vector and then resolved 6 OMX names — a malformed `JointState` republished at 2 Hz for the life of the container.

### Unreleased, 2026-08-03 — 1.97 GB of NVIDIA developer tooling that the CUDA slim was never able to see

The amd64 `SLIM_CUDA=1` step in `docker/physical_ai_server/Dockerfile` has, since it was written, removed CUDA with `rm -rf /usr/local/cuda* /usr/local/nvidia`. That is where the CUDA **toolkit** lives, and the step's own asserts (`torch.version.cuda is None`, no surviving `nvidia-*`/`triton` wheels, `[ ! -d /usr/local/cuda ]`) all passed, so the slim looked complete. It was not. The `nvidia/cuda:12.8.0-devel` base also drops two large payloads OUTSIDE that prefix, which no glob rooted at `/usr/local` can reach:

- `/opt/nvidia/nsight-compute` — **1192.1 MB**, the GPU kernel profiler, including a 180 MB `libQt6WebEngineCore.so` (a browser engine, in a robot arm's ROS image)
- `/usr/lib/x86_64-linux-gnu/libnccl.so.2.25.1` (383.6 MB) + `libnccl_static.a` (390.2 MB) — **773.8 MB** of multi-GPU collective communication

Together 1.97 GB, shipped in every student download through v2.14.0. The failure mode is instructive: nothing was broken, no gate was red, and the one check that could have caught it — the `docker-publish.yml` amd64 size ceiling — was set to 11 GB against an image that actually measured 7.53 GB, so it fenced nothing. A ceiling with 1.5x slack is not a ceiling.

**Proving them dead, rather than assuming it.** By the time the slim runs the image is on `torch-2.7.0+cpu`: `torch.version.cuda is None`, `torch.distributed.is_nccl_available()` is False, there is no `libtorch_cuda.so` and no `site-packages/nvidia/`. The load-bearing evidence is a `DT_NEEDED` sweep over `/opt/ros`, `/usr/lib` and `/usr/local/lib` returning **zero** declarations of either soname. The only FUNCTIONAL reference is the `cuda_libs` dict in `torch/__init__.py`, reachable solely from `_load_global_deps()`'s `except OSError` fallback via `_preload_cuda_deps` → `_get_cuda_dep_paths`, which globs `<sys.path entry>/nvidia/<folder>/lib` — the pip wheels the same block has already uninstalled — and `sys.path` holds no `/usr/lib/x86_64-linux-gnu`. `/opt/nvidia/nsight` is referenced once, by a stale XDG menu entry (`/usr/share/applications/nsight-compute-2025.1.0.desktop`) now removed alongside.

An earlier draft of this entry claimed the strings appear nowhere else, and adversarial verification refuted that: the base image's `NV_LIBNCCL_PACKAGE_NAME` / `NCCL_VERSION` env vars persist in captured colcon `*.sh.env` files and build logs, and `/usr/lib/x86_64-linux-gnu` **is** listed in `/etc/ld.so.conf.d` — it is the default system lib dir. Both are inert, and the distinction is worth keeping: the defensible claim is *nothing declares or dlopens the soname*, not *the string is absent*. A name in a stale environment capture, or a directory on the loader search path, is not a dependency. A candidate image with exactly these deletions was built against the released 2.14.0 image, flattened, and passed all four build-time smoke gates plus a full container boot: four ROS nodes alive, 66 services, rosbridge `:9090` and web_video_server `:8080` both serving — the last of which matters because web_video_server dies SILENTLY on a missing library (tiny `docker logs`, and the compose healthcheck only probes `:9090`), so its presence in `ros2 node list` is the real signal.

**Measured: 7.53 GB → 5.56 GB uncompressed, 2.626 GB → 1.592 GB compressed — a 39 % cut in what a student on a school connection actually downloads.** For once the headline number is the one that matters, because the compressed figure IS the download.

**The constraint that makes this safe is the branch it lives in.** It must stay inside `if [ "$SLIM_CUDA" = "1" ]`, which `build-images.sh` passes for amd64 ONLY, and "consolidating" it out is a regression in two directions at once: Jetson/arm64 legitimately KEEPS its GPU torch (NCCL is a real dependency there) and is never flattened, so the deletion would buy zero download bytes for real runtime risk; opi has neither path at all (measured 0 MB), so it is a no-op there regardless. Everything is written nonexistence-tolerant because the block runs under `set -eux`: `rm -f`/`rm -rf` treat missing operands as success and POSIX sh passes an unmatched glob through literally, so `libnccl.so*` degrades into exactly such a missing operand. `/opt/nvidia` itself is reaped with `rmdir`, not `rm -rf` — it goes only if these deletions actually emptied it, so a future base that puts a second tool there cannot be silently swept away. On today's base that `rmdir` **never fires**, and that is the correct outcome rather than dead weight: the base also keeps `/opt/nvidia/entrypoint.d/` + `nvidia_entrypoint.sh` there, so the directory is never empty and the call always falls into its `|| true` (verified in a real build trace: `+ rmdir /opt/nvidia` → `+ true`), leaving `/opt/nvidia` at ~2.5 KB. Do not "fix" it into an `rm -rf`; the whole point is that it cannot take a future tenant with it.

**The ceiling was recalibrated to 7 GB** (`docker-publish.yml`, "Assert amd64 server image is CUDA-slimmed"), ~1.26x over the measured 5.56 GB. That still catches what the gate exists for — a CUDA-back image is ~16 GB, and silently losing both deletions again lands at 7.53 GB and fails — while keeping enough slack that a normal build cannot false-fail, since a false failure blocks a release and is the worse outcome. The opi ceiling was deliberately left at 11 GB: this change does not touch the opi image, so there is no measurement to recalibrate against, and the two gates are not meant to move in lockstep.

**The gate also stopped reading `docker image inspect .Size`, and that turned out to be more than a comment fix.** `.Size` returns UNCOMPRESSED layer bytes on a classic overlay2 image store — the reading the ceiling was calibrated against — but on a daemon with the containerd snapshotter enabled it returns the COMPRESSED size instead. Reproduced on Docker 29.4.3, where the released image reports 2.626 GB rather than its true 7.53 GB. The first draft merely documented that hazard and asserted the 7 GB ceiling "holds under either interpretation". Verification showed that is true only in the sense that it never false-fails: under the compressed reading the gate catches **nothing**, because a CUDA-back image at ~16 GB uncompressed compresses to roughly 5.6 GB at this image's own ~2.9× ratio and sails under 7 GB. An inert gate is worse than a loose one, because it reports green. The step now measures with `docker image history --human=false`, which sums uncompressed layer diffs on BOTH stores, so the gate means the same thing wherever it runs — and the old 11 GB ceiling had the identical hole, so this closes a pre-existing blind spot rather than one introduced here. `--human=false` is what makes the values raw integers instead of strings like `"1.19GB"`.

The opi ceiling was left at 11 GB on `.Size`: at a locally-measured 4.58 GB uncompressed it has ~2.4× slack and survives either reading, so it is not urgent — but its comment previously described 11 GB as "matching the amd64 gate" and rejected 7 GB as too tight, both of which this change falsified. It now says plainly that the two gates are not meant to move together (amd64 is measured, opi is not) and that tightening opi without also moving it to `history` would make it silently store-dependent.

### Unreleased, 2026-08-02 — one shared Windows admin account across a school: a roaming cache, an invisible distro, and a student identity that outlived its student

A German school runs EduBotics on many Windows student PCs under ONE shared Windows admin account, in parallel. Three problems fell out of reading the code against that deployment.

**1. `ROS_DOMAIN_ID` was cached in the roaming half of the user profile.** `gui/app/config_generator::_resolve_ros_domain_id` resolved `EDUBOTICS_ROS_DOMAIN` env → persisted file → `sha256(str(uuid.getnode())) % 233` → persist. Two properties combined badly. First the seed: `uuid.getnode()` is unstable on multi-NIC / VPN / docking-station PCs — which is precisely WHY the persist existed. The persist was never an optimisation; it was a correctness crutch compensating for an unreliable seed, and that is what made it authoritative. Second, WHERE it lived: `%LOCALAPPDATA%\EduBotics\.ros_domain_id`, a USER-PROFILE path, read BEFORE the derivation. So any mechanism that copies a profile between machines — a roaming profile, an FSLogix container, AppData redirection, or a golden Windows image captured after a first launch — pinned every PC in the school to the ONE domain of whatever machine the profile came from. The existing docstring already named the `getnode()` hazard; nobody had joined it to the file's location. `/leader/joint_trajectory` is the arm command rail, so a domain collision is not a cosmetic DDS problem: one student's teleop or inference can drive another student's arm.

**The fix is a stable seed, and then NO cache at all.** `_read_machine_id()` — the Windows twin of the Pi's `/etc/machine-id` read — composes `HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid` with the computer name (`HKLM\SYSTEM\CurrentControlSet\Control\ComputerName\ActiveComputerName`, falling back to `%COMPUTERNAME%` then `socket.gethostname()`), joined by `\x00`. The registry reads are standard-user, no elevation, and the Cryptography open carries `KEY_WOW64_64KEY` because that key IS WOW64-redirected (a 32-bit interpreter would otherwise read the `WOW6432Node` view).

**Both halves of the name half needed a decision, because with no cache the seed IS the pin: any source switch that changes the STRING moves the PC to a new domain.** So the three sources go through `_canonical_computer_name` — short name, stripped, upper-cased — which folds the spellings one machine can legitimately have: `gethostname()` can return the DNS form `pc-a12.schule.local`, and case is not guaranteed to match across the registry, the environment block and the socket call. NetBIOS names are case-insensitive and dotless, so canonicalising loses nothing a Windows computer name can carry. And the ORDER is a decision, not an accident: `ActiveComputerName` is asked FIRST because it is the OS's own record of the name the machine answers to NOW, while a shell started before a rename carries the stale `%COMPUTERNAME%` for its whole lifetime — that is the one divergence canonicalisation cannot fold, since the two are genuinely different names. `gethostname()` is last for the mirror-image reason. Both hops are now fenced by `tests/test_config_generator.py::TestMachineIdChain`, and they were NOT equally covered before — measured, not assumed: swapping registry-before-`%COMPUTERNAME%` left all 849 tests green, because the pre-existing chain tests supply only ONE name source per call, which is exactly the arrangement in which order cannot matter; swapping `%COMPUTERNAME%`-before-`gethostname()` was already caught, but only as a SIDE EFFECT of `test_every_name_source_and_spelling_yields_the_SAME_domain` leaving `hostname` at a distinct default, i.e. with a failure message about nothing in particular. Both are now direct, named assertions. **The composite is deliberate and neither half is redundant**: `MachineGuid` is regenerated by `sysprep /generalize` but NOT by a plain disk clone, so a school imaging without generalize hands every PC the same guid AND the same cloned profile — exactly the collision this function exists to prevent; the computer name is unique across a domain-joined fleet and diverges the moment a clone is renamed or joined. The one primitive that would make the composite unnecessary, the SMBIOS system UUID, is named and dismissed in the docstring: it needs WMI or a subprocess on the tkinter startup path, and OEMs ship all-zero or batch-duplicated UUIDs — failing in precisely the cloned-fleet case it would be bought for.

An intermediate revision kept the cache and FINGERPRINTED it (line 2 = `sha256(machine_id)`, mismatch re-derives). That shipped for a day and was then **deleted outright**, because the argument does not close: a Windows cache must be either copy-proof or a stabiliser for the `getnode()` fallback, and it cannot be both — the fingerprint IS `_read_machine_id()`, so exactly when no identity resolves and getnode() is the seed that needs stabilising, there is nothing to stamp with and the entry can never be trusted on re-read. Copy-proofing is the half that matters, and once the cache is copy-proofed it can only hand back what re-deriving on the same machine hands back. There is also no *other* path to put it on: `%ProgramData%` is captured by a golden image just as `%LOCALAPPDATA%` roams. So `constants::ROS_DOMAIN_FILE`, `_read_persisted_ros_domain_id`, `_persist_ros_domain_id` and `_machine_fingerprint` are gone, and the absence carries a long WHY comment because the next reader will want to re-add one. **The Pi twin keeps its cache and that is correct**: `/var/lib/edubotics/.ros_domain_id` is machine-local, cannot travel, and legitimately stabilises the Pi's own fallback.

Cost: a ONE-TIME domain change on every existing Windows install, on first launch after upgrade (the seed moved off `getnode()`; the old file is simply no longer read). Safe, and the reason is a lifecycle invariant that already holds — `gui_app::_run_prerequisite_checks_body` calls `docker_manager.ensure_environment_stopped()` on every launch, after the dockerd-ready gate and BEFORE any `.env` regenerate — so no container survives on the old domain. No log line was added: `gui_app` already echoes the whole generated `.env` line-by-line into the Protokoll, so `ROS_DOMAIN_ID=<n>` is support-visible on every „Umgebung starten". (An earlier draft justified the silence with "no caller of `generate_env_file` holds a logger", which is simply false — `gui_app` calls it from a scope holding `self._log`.) `docs/KNOWN-ISSUES.md` records the shift for operators keeping per-PC notes.

`EDUBOTICS_MACHINE_ID` is both the test seam — the deps-free suite must resolve an identity on macOS/Linux, where the registry probe returns None — and an ops escape hatch for a fleet whose imaging defeats both probes. It is read at CALL time inside `_read_machine_id`, not frozen into a module constant at import (that shape gave it two bindings, only one of which a test could patch, and made it behave unlike the `EDUBOTICS_ROS_DOMAIN` rollback it sits beside). `tests/test_ros_domain_twin_lockstep.py` AST-parses both twins (it cannot import `pi_agent` any more than the production code can): shared symbols, the [0, 232] clamp, the shared seed spelling `_read_machine_id() or str(uuid.getnode())`, the usual zero-file floor, and BOTH intended divergences asserted positively — seed source (Pi = a file, Windows = registry + hostname) and cache (Pi persists, Windows must not). **Its env-first assertion had to be rebuilt**: the first version compared `src.index(...)` positions inside `ast.unparse(fn)`, which KEEPS the docstring — and both docstrings spell out "EDUBOTICS_ROS_DOMAIN env override → persisted file", so the first hit was always the prose. Measured: reordering the Windows resolver so the cache read came first left the lockstep GREEN, and reordering **the Pi** the same way left GUI 838 OK *and* pi_agent 575 OK — the Pi's documented one-variable rollback was fenced by nothing at all. It is now statement ORDER over the docstring-stripped body: no statement that can `return` may precede the env read.

**2. A wrong-Windows-account install now diagnoses itself.** WSL2 distros are registered PER WINDOWS USER (`HKCU\...\Lxss`), and the installer is `PrivilegesRequired=admin` — so on a managed PC where a DIFFERENT admin elevates, `wsl --import` registers the distro in the admin's hive and the student's un-elevated GUI cannot see it. The GUI blamed a stale WSL-service state and told the student to reboot, which can never help. `finalize_install.ps1` now stamps its marker `SUCCESS <iso> user=<name> distro=<name>` on the success path (it previously left it reading `started …`, so the GUI could not tell what the elevated side observed, nor as whom), and the GUI's `exit 0 + distro-not-visible` branch compares that `user=` against `%USERNAME%`. `EXIT_DONE` implies finalize ran `Test-DistroRegistered` and it PASSED — every other outcome leaves through `Fail-WithNextAction` — so exit 0 + invisible + a different user is an inference from the contract, not a guess. A missing, same-account or unparseable marker keeps the previous message byte-for-byte.

**Two things that had to be got right there.** ENCODING: PS 5.1's `Set-Content` default is the system ANSI codepage while the GUI decodes UTF-8, so on a German PC „Müller" was written cp1252 and read back as „M�ller" — which can never casefold-match `%USERNAME%`, meaning the new branch fired on the SAME account and replaced correct reboot advice with advice that cannot help, for the exact population the feature was written for. Every marker write is now `-Encoding UTF8`, the read is `utf-8-sig`, and a U+FFFD anywhere in the parsed name is treated as unparseable rather than as a different account. DISCRIMINATION: `preflight_system.ps1`'s new fifth check fires on "the machine-wide `%ProgramData%\EduBotics\wsl\ext4.vhdx` is on disk but `wsl --list` for THIS user does not show the distro" — which is the SYMPTOM, not proof of the cause. `import_edubotics_wsl.ps1` removes a partial VHDX after a failed import under `-ErrorAction SilentlyContinue`, and that removal commonly fails while the WSL service or an AV scanner holds the handle, reproducing the identical signature with no account problem at all. The check therefore reads the same `user=` field: only a name that DIFFERS earns the `FEHLER` that names one cause; everything else gets a `WARNUNG` naming both, with a remedy that fixes either. Telling a student on a managed PC to log in as somebody else is not advice they can act on.

**3. Student identity outlived its student in the browser.** One shared Windows account means one WebView2 profile means one `localStorage`. `edubotics_userId` — the HF account/org recordings upload under — was seeded into Redux initial state, re-persisted on every `setTaskInfo`, and cleared by nothing on sign-out; `StudentApp` rendered no „Abmelden" at all (the only sign-out buttons lived on the Training and Inferenz pages, so a student on Start / Aufnahme / Roboter Studio could not hand the PC over).

`utils/sessionScope.js` is the STUDENT/MACHINE key registry: clear what belongs to the PERSON (identity, work, choices about their work), keep what belongs to the MACHINE (rig config, and the shared PC's window furniture a sign-out must not make the next student rebuild). An explicit allowlist of literal names, never a prefix sweep — the dock keys share `edubotics_workshop_` with keys that DO get cleared, and `edubotics:workshop:theme` would be missed by that prefix entirely.

**Storage was only half of it, and the half that mattered less.** `state.tasks.taskInfo.userId` is what `useRosServiceCaller` sends as `user_id` on START_RECORD, and `resetTaskInfo`/`resetTaskStatus` were dispatched nowhere in `src/`; `App.js` mounts `StudentApp` unconditionally with no `!session` gate, so a sign-out neither unmounts nor reloads. Executed: scrub the storage, and the very next `setTaskInfo` — InfoPanel dispatches the whole `info` object on the first keystroke, and the reducer re-persists any truthy `userId` — wrote the deleted key straight back. Student B would have recorded under Student A's HuggingFace account. So the scrub and the in-memory reset were made one operation: **the `utils/signOut::signOutStudent` thunk** does Jetson release → `dispatch(signedOut())` → storage scrub → awaited `supabase.auth.signOut()` → the scrub AGAIN → reload, and it replaced SIX hand-written copies of that sequence across five files (StudentApp ×1, WebApp ×2, TrainingPage ×1, InferencePage ×1, useMeProfile ×1 — an earlier draft of this entry said seven, counting the button this round ADDED) whose ORDER was prose in two other modules and enforced nowhere. A thunk rather than a function taking `dispatch`: the access token and the claimed Jetson id come out of `getState()`, and three of the five call sites had been getting one or both of them wrong or omitting them. `sessionScope.test.js` now asserts `supabase.auth.signOut()` appears in exactly ONE non-test file — matched over the whole file, not line by line, because `await supabase\n.auth\n.signOut()` is the same blind spot the hard-coded list had.

**The in-memory half started as an enumeration inside `signOut.js`, and that shape was wrong.** It imported four slices and dispatched their individual resets — i.e. it kept the list of "which slices hold student data" in the one file that owns none of them. Review found a FIFTH the list had missed (`workshop`: `unsavedBlocklyJson`, `selectedWorkflowId`, and `restrictedBlocks`, which `setActiveTutorial({id:null})` does not clear despite the comment next to it claiming otherwise — WorkshopPage seeds the editor from `unsavedBlocklyJson` when the cloud fetch fails, so on a `reload:false` sign-out the next student opened Roboter Studio holding someone else's program), and there was no reason to think a sixth would not follow. It is now ONE broadcast, `session/signedOut`, that every slice answers for itself in its own `extraReducers` — `auth`, `tasks`, `training`, `editDataset`, `workshop`, `teacher`, `admin` — and `signOut.test.js` proves the property against the REAL root reducer with a storage-seeded sentinel, so a slice written tomorrow is covered without that file being touched. `resetTaskInfo`/`resetTrainingState`/`resetEditDatasetState`/`clearSession`/`resetTeacher`/`resetAdmin` are gone: each was a second way to do the thing the broadcast does.

Two traps inside the resets. **The two HYDRATING slices — `taskSlice` and `trainingSlice`, and only those two — rebuild from a snapshot-free DEFAULTS constant** (`defaultTaskInfo`, `defaultTrainingState` + `defaultTrainingInfo`) and never from their `initialState`: those seeds (`savedUserId`, `savedTrainingInfo`) are MODULE-LOAD snapshots of `localStorage`, so a plain reset hands back the id of whoever was signed in when the page loaded — restoring the exact leak the scrub just deleted. Each `initialState` is now spelled as a visible hydration line over its defaults so the trap is legible rather than remembered. The rule does NOT generalise, and an earlier draft of this entry said it did: `adminSlice`, `editDatasetSlice` and `teacherSlice` read no storage at all, so their `() => initialState` is correct and a future editor must not "fix" it. And `training`'s handler was INVERTED into a keep-list: the old form enumerated the 13 fields it reset and said nothing about the 3 it silently retained, which is the non-obvious half — `topicReceived` and `lastUpdate` are facts about the RIG's ROS topic, and `cloudJobsRefreshCounter` is a monotonic nonce `pages/TrainingPage.js` refetches on (an earlier draft of this entry credited `MyModels`, which never reads the counter — it receives `refetch` as a prop), so resetting it moves a counter backwards. `workshop` is the one selective handler: calibration describes the CAMERA and the TABLE, is persisted server-side, and clearing it would send the next student through a 20-frame ChArUco capture for nothing.

The RELOAD is the completeness backstop (a fresh document re-runs every module-level storage seed and drops every timer and closure holding the old session), but it is not unconditional: the three INVOLUNTARY paths — the two wrong-role bounces and `useMeProfile`'s 401 — pass `reload: false`, because each has just shown a German toast the student has to read. It is also not guaranteed: a student can DECLINE `StudentApp`'s `beforeunload` prompt. Two consequences were handled. „Abmelden" is disabled while an activity is in flight, with a German title naming WHICH — signing out mid-recording wiped the local form while the SERVER-side recorder kept going. And the control stays on screen once a handover has been STARTED: after the sign-out the session is null, so a control gated on the e-mail alone vanished and stranded the student half-signed-out with no way to retry.

**The block gate then had to be widened twice, and the second time it was the gate itself that was wrong.** First: it read `taskStatus.running` alone, and Roboter Studio activity lives in `state.workshop` — a running Blockly program or a half-captured calibration is invisible there — so it now also asks `selectWorkflowRunning` and `selectCalibrationHasUnsolvedCaptures`. Second, and worse: every one of those inputs is written ONLY by a rosbridge message and nothing clears them on a drop (`resetTaskStatus` exists and is dispatched nowhere; the heartbeat watchdog writes only `heartbeatStatus`), so a socket death while the last tick said RECORDING left „Abmelden" disabled for the LIFE OF THE DOCUMENT — a regression in REACH against the two page-level buttons this round deleted, which were gated on nothing. All three branches now require `heartbeatStatus === 'connected'`: a report that can no longer be observed is not evidence. Clearing `running` on the disconnect edge was the alternative and was rejected — it is also read by `beforeunload`, by the InfoPanel/InferencePanel editability gates and by RecordPanel, and the server-side recorder keeps recording whether or not the browser can see it, so publishing "no task is running" to all of them to widen one button would be a lie. The calibration branch needed two guards of its own: `framesCaptured` LATCHES (nothing resets it on leaving a step or the page), so it is ANDed with `!calibrated` and with being on the Roboter-Studio page, and `recalibrating` is deliberately NOT a trigger because nothing clears it but finishing all three steps — a student who pressed „Kalibrierung neu starten" and changed their mind would otherwise be unable to hand the PC over at all. `calibState`, which `CLAUDE.md` named as the calibration signal, turned out to have NO dispatcher anywhere in `src/`: a guard keyed on it would have been inert.

**And one tick undid all of it.** After `signOutStudent` ran, a single `/task/status` message restored the previous student's id into BOTH Redux and localStorage — `useRosTopicSubscription` adopts `msg.task_info.user_id` when non-empty, `setTaskInfo` re-persists a truthy userId, and the ROS node keeps its own copy for the life of a task. Nothing unsubscribes on sign-out and nothing can: the browser still has to show the running task. Executed, after the reset: `AFTER TICK -> localStorage: schule-A | redux: schule-A`. Reachable with NO user action at all via a mid-lesson 401. The first fix gated the ADOPT of that one field on `auth.isAuthenticated`, which was the wrong QUESTION: student B signing in while the node still held A's `user_id` inherited it anyway, because somebody IS signed in. It is now an IDENTITY comparison against `auth.hfUsername` — the same id space, since `useMeProfile`'s auto-link PATCHes `/me` with the selected Benutzer-ID, i.e. the value the recorder sends — and fail-safe by construction: `hfUsername` is null until `/me` resolves and is cleared by `signedOut`, and a null never equals a non-empty id. The rig identity (`robot_type`/`robot_profile`/`capabilities_json`) keeps flowing on the same tick; the Redux-wipe scar says never to gate those. A latch was rejected for a separate reason: the DEFAULT sign-out reloads, which clears any latch while the robot still holds the id. Accepted cost, stated in the code: a student who never signs in at all (recording needs no cloud login) no longer inherits the id of a task started elsewhere, in a field that is read-only while a task runs.

The old `SIGN_OUT_FILES` guard was worth a note of its own: it hard-coded the five files that called `signOut()` and justified that with "a glob would silently accept a new file that forgot the scrub" — which is backwards. Measured: adding a new file with a bare `supabase.auth.signOut()` left 25/25 passing, and deleting `'edubotics_userId'` — the key the whole module exists for — from `STUDENT_SCOPED_KEYS` left 452/452 passing, because every assertion derived its expectation from the exported arrays. The literal names are now pinned, a coverage scan resolves every `localStorage`/`sessionStorage` call in `src/` (including the `const FOO_KEY = '…'` indirection most keys use) and demands two-way set equality against STUDENT ∪ MACHINE ∪ IGNORED, and the file list is a glob. Two later corrections to that scan: it skips comment-only lines (a `//`-quoted example forced a reader to classify a key that does not exist), and it understands `idb-keyval` — `components/Workshop/useAutosave` puts the whole Blockly workspace in IndexedDB under a namespaced key, so the scan was reporting full coverage while blind to the largest artefact a student leaves behind. `IGNORED_STORAGE_KEYS` became a reason-MAP for the same reason the lists are explicit: "ignored" is the category that rots, and a bare name tells the next reader nothing about whether they may re-classify it. What the scan is WORTH is stated in the module, and it changed with this round: `ci.yml::react-tests` now runs the whole vitest suite, so the coverage scan is a gate rather than a habit. Its bound is REACH, not enforcement — a receiver spelled literally or aliased once is resolved, and any other expression yielding a Storage object is REFUSED as unresolvable rather than silently missed.

**The awaited revoke turned out to be a WINDOW, not a boundary — twice over.** The first ordering put `dispatch(signedOut())` AFTER the `await`, and the old order was PINNED by a test (`expect(broadcastIndex).toBeGreaterThan(signOutIndex)`). During that await `auth.isAuthenticated` was still true while storage was already scrubbed, so one `/task/status` tick (~2 s cadence, against a revoke of hundreds of ms) re-adopted the id into Redux and — through `setTaskInfo`'s re-persist — back into the deleted key, and the reload re-hydrated it: `AFTER RELOAD: taskInfo.userId="schule-A"`. Everything local and synchronous now precedes the remote call, the scrub REPEATS after it (every timer and pending handler in the document survives the await, and `setTaskInfo` re-persists whatever object ITS caller captured), and the source test pins the whole SEQUENCE instead of one pairwise comparison.

And the revoke's return value was DISCARDED. `@supabase/auth-js::_signOut` early-returns `{ error }` for any `admin.signOut` status other than 404/401/403 — the promise RESOLVES, nothing throws, and `_removeSession()` never runs, so `sb-<ref>-auth-token` survives with the previous student's session restorable. A captive portal answering 502 is the realistic school case, and the reload then restores that session while presenting a completed handover. `scope: 'local'` is not an escape hatch: `_signOut` calls `admin.signOut(accessToken, scope)` BEFORE it looks at the scope. A reported failure — or a throw — now falls back to `sessionScope::clearSupabaseSessionKeys`, which sweeps `sb-*-auth-token` and its PKCE `-code-verifier` sibling BY PATTERN. That is the one place the module's literal-allowlist doctrine cannot apply, because the key name carries the project ref; it is reached only after the revoke has been attempted and has reported failure, so hand-deleting the key never skips the server-side revoke.

**Two guards were narrower than they claimed.** The sentinel test seeded only `edubotics_userId` and `edubotics_trainingInfo`, so a slice hydrating from `edubotics_workshop_tempo` — a LISTED student key — with no handler passed both suites, and so did a slice holding student data that never came from storage at all (an e-mail, a fetched roster): storage coverage structurally cannot see the latter. It now seeds one DISTINCT sentinel per `STUDENT_SCOPED_KEYS` entry, and a second, STRUCTURAL guard derives the slice set from `store.js`'s own import map and demands that every reducer either declares a `session/signedOut` handler or sits on a reasoned exemption list. The list ended up with THREE entries. `ros` and `ui` were the two undecided ones and are on it as deliberate non-answers — `ui.hfUserList` is the RIG token's account list, a machine fact, and clearing it would empty the Benutzer-ID selector for the never-signed-in recording path; `jetson` is the third, and it is on the list for a different reason: it IS handled, but imperatively and FIRST, because its release beacon needs the JWT the revoke invalidates, so a reactive handler would run too late to be that. The storage SCAN had a blind spot of its own: it required a literal `localStorage`/`sessionStorage` receiver, so `const ls = window.localStorage; ls.setItem('edubotics_x', v)` was neither discovered NOR reported — the module advertised fail-loud on an unresolvable KEY and said nothing about an unrecognised RECEIVER. Aliases are now resolved and every other Storage-yielding expression is refused.

**And the whole React suite was orphaned, which is why two pre-existing problems were fixed in the same pass.** `ci.yml::react-tests` now runs `npm test` — the WHOLE suite, 49 files — so every guard above is blocking; before it no workflow ran vitest at all and 47 files had never been executed by CI. A new job may not inherit a flaky safety test, and one was measured: `JogPanel.test.jsx`'s limp-arm `pagehide` re-torque guard failed ~1.8 % of suite runs (4 of 220) on pristine HEAD, and the cause was in the test. It awaited `findByRole('button', {name:'Arm festsetzen'})`, whose MutationObserver resolves on a DOM mutation produced at React's COMMIT, while `handGuideOnRef.current` is written by a `useEffect` in the PASSIVE-EFFECT phase scheduled AFTER that commit — so when the microtask won, `refixArm` read a stale `false` and returned early. Both captured failures showed the identical inverted ordering (`PROBE refixArm ref=false` before `PROBE refEffect ->true`), and the test's own comment asserted the false assumption. It now gates on `onHandGuideChange(true)`, which a SECOND effect declared AFTER the ref-writing one produces: React runs a commit's effects in declaration order, so observing it proves the ref assignment already ran. Not fixed by disabling parallelism, retries, or a flake marker; the safety intent is intact — making `refixArm` stop re-torquing still fails it. The other pre-existing hole: `python-tests`' compileall step printed „Can't list <dir>" and exited 0, so a renamed root made it vacuously green. It now carries the repo's standard zero-file floor per root (exists + ≥1 `.py`), which the four `ps_*` guards and the three lockstep tests already had.

Two smaller things. The student's own e-mail had become effectively HOVER-ONLY: `TrainingPage` lost its header readout, the rail carried it in a `title` plus Avatar initials, and the only text left was one prose sentence on the Training tab — on the shared-account PC this round is about, „am I signed in as me?" has to be answerable at a glance, so the rail and the mobile header each render it as TEXT, outside the button, which greys out exactly when a student checks. And `pages/__tests__/TrainingPage.gate.test.js` carried a dead `vi.mock('../../hooks/useJetsonConnection', …)` for `resetJetsonOnLogout` — a symbol that module no longer exports, on a path `TrainingPage` does not import. It was the last reference to the old path and a landmine: it replaces the whole module with a single-key object, so the day anything in that page's graph imports the hook it would resolve to `undefined`.

One layering fix rode along. `utils/signOut` imported `resetJetsonOnLogout` from `hooks/useJetsonConnection`, pulling react-redux, react-hot-toast and the rosbridge singleton into the util layer. The Jetson reset and its refresh-marker helpers moved to `features/jetson/sessionReset`, which both the util and the hook import; dependencies run one way. It is deliberately NOT a `session/signedOut` listener like the slices — it is an authenticated network call that must happen while the JWT is still valid, so it is ordered explicitly rather than reacting to the action that ends the session.

**Closing the round (2026-08-03): the three items the first pass left as owner calls.** All three are the same shape — something scoped to a PERSON living in a container scoped to a MACHINE.

**The `.env` sibling of the roaming cache carried a real credential.** Fixing `ROS_DOMAIN_ID` left `%LOCALAPPDATA%\EduBotics\.env` untouched, and it holds `HF_TOKEN` — unmanaged precisely so it survives every regenerate and Factory Reset, which is exactly why a copied profile handed one student's HuggingFace credential to every PC in the school and compose forwarded it. `write_hf_token` now stamps `HF_TOKEN_MACHINE = sha256(_read_machine_id())` beside it, reusing the identity primitive the domain work added rather than inventing a second notion, and storing a HASH because the `.env` is the artefact support collects. **Two decisions were not obvious.** First, ignoring a foreign token is not enough — it is unmanaged, so it would sit in the file for the next start to forward — so it is DELETED, and because that is a deletion of a credential it is reported in the Protokoll. Enforcement is split: `bind_hf_token_to_this_machine` runs from `__init__` BEFORE `_build_ui` (Schritt D's label reads the `.env`, so the purge has to precede it or a deleted token still shows as saved and nobody is re-prompted) and does the deleting and the reporting; `_read_unmanaged_lines` separately never carries the pair forward, which is what makes "a foreign token cannot reach `HF_TOKEN=${HF_TOKEN:-}`" true for callers that never pass through startup — `_rs_set_leader_mode` regenerates at runtime on the `:8769` thread. On the foreign path the token is written first and the stamp second: reversed, a crash between the two atomic writes leaves an UNSTAMPED foreign token, which the adopt branch would claim. Second, **an ABSENT stamp is LEGACY, not foreign** — the opposite call from the domain cache, whose legacy handling was to re-derive, because re-deriving costs nothing and nobody notices while re-prompting costs every student in the field a trip to huggingface.co. `EDUBOTICS_HF_TOKEN_ANY_MACHINE=1` is the opt-out for a school that deliberately bakes ONE service account into a golden image, and it gives the protection up entirely. The Pi needs none of it: `/etc/edubotics/.env` cannot roam.

**The Blockly autosave's fallback bucket was the localStorage bug one layer down.** `useAutosave` namespaced IndexedDB by Supabase user id but fell back to the BARE key when there was none — and the student app is fully usable without a login, so every signed-out session shared one bucket and the next student restored the previous one's workspace. The two fixes considered in the first pass really were worse than the disclosure; the third was not: namespace EVERY bucket, the un-scoped case by a per-browser-session id. sessionStorage is the carrier for a reason that picks itself — crash recovery must survive a RELOAD (a module variable would not) and the bucket must not survive the WINDOW (localStorage would), and on the student surface the tab IS the WebView2 window. The signed-in path is byte-identical. The pre-namespacing bucket is deleted once on mount by literal name, never through `keys()`, because a pattern sweep over that namespace could match a real `:<user id>` bucket and destroy work. The new sessionStorage key is classified IGNORED rather than STUDENT for a mechanical reason worth naming: `clearStudentScopedStorage` is a localStorage loop, so listing it there would no-op silently while the test that seeds keys into localStorage passed — the same reason `edubotics.jetson.reconnect` sits there.

**And the marker parse got the twin file the other twins have.** `test_finalize_marker_twin_lockstep.py` fences the two decisions `PreflightAccountScopeTest` could not reach: the shared `user=` field key (plus the PowerShell skip-offset, which is a magic number coupled to the key's length) and that BOTH readers compare case-INsensitively. Phrased over extracted structure, not substrings — the Python side by AST, so folding only one operand fails; the PowerShell side by a comparison-operator scan that refuses any `-c` form and .NET's `String.Equals`/`Compare`, which carry no operator at all. What is left uncompared is named as unreachable rather than as a gap: both readers take the FIRST matching line, and no marker shape `finalize_install.ps1` writes can contain two.

### Unreleased, 2026-07-26 — edu6 sim sweep round 2: a grasp with NO room to approach was reporting „Würfel gegriffen.", and seven more

The Roboter-Studio sim is functionally 1:1 with the real world, so the whole grasp/place surface was swept through the REAL `Edu6IKSolver` in it — many scenarios, one cube — rather than reasoned about. Eight defects, one of them a false success claim, and five of the round's own premises turned out wrong on re-derivation, which is the more useful half of the story.

**F1, the bad one: a grasp with no room to approach from above was reported as SUCCESS.** `_solve_grasp_and_approach` bisects the hover down to the largest reachable value; at the innermost and outermost rings of the pick band it reaches **0 mm**, so `above_q == grasp_q` AND `lift_q == closed_q`. There is then no descend and no lift-out: the arm slides SIDEWAYS into the object at grasp height, `check_grasp_held` reads HELD (the jaws genuinely were blocked — by an object being shoved across the table), and „Würfel gegriffen." prints. Measured, then independently re-measured at the ≤2 mm floor: edu6 r ∈ **[0.0325, 0.0347] ∪ [0.2062, 0.2082]** (19 of 704 radii, 2.7 % of the band), OMX world x ∈ [0.26875, 0.26900] — **a SHARED defect, not edu6-only**, a 0.25 mm sliver at the OMX's annulus lip. (The narrower `[0.0325, 0.0335] ∪ [0.2075, 0.2082]` that first went into the comments is the *rise-exactly-zero* sub-band, 9 radii — a different measurement; the counts were always exact, the interval labels were not.) The floor is `_MIN_APPROACH_CLEARANCE_M = _APPROACH_BISECT_TOL_M` (2 mm), chosen because it is the bisect's own resolution: the smallest non-zero clearance it can report is 1.875 mm, so at or below that "some clearance" and "none" are indistinguishable and accepting the number means accepting an unverifiable one. It refuses EXACTLY the measured non-grasps (0 newly-accepted, 0 differing joint outputs across dense sweeps on both arms). The physically ideal threshold — `object_height − grasp_depth` = 15 mm, where the fingertips stop being above the object's top — would cost 12.1 % of the band and is a product decision, so it is warned about rather than enforced. It raises **`GraspSkip`**, not `WorkflowError`, because the condition is positional and per-instance and `_select_nearest_reachable` sorts by distance: a cube near the base is picked FIRST, so a hard abort would kill a 3-cube program. Scoped OFF for `drop_at` — a place has no false success to claim and its clearance is documented optional; refusing there would undo the release-clearance bisect that shipped hours earlier.

**F6, why nobody would have noticed F1 from the logs:** the clamped-approach warning fired on **100 %** of edu6 grasps (685/685 swept runs, 936 warnings), because the 60 mm hover is unreachable at *every* radius on this arm — max achieved 50.6 mm at r = 0.120. A warning that always fires is not a warning. `_APPROACH_WARN_FRAC = 0.25` is derived rather than tuned: `0.25 × approach_clear_m (0.060)` = `object_height_m − grasp_depth_m` (0.030 − 0.015) on BOTH shipped catalogs, expressed as a fraction so it tracks a re-tuned recipe. Fire rate edu6 685 → 66, OMX 55 → 7. Its reason line no longer says „Ziel liegt am Rand des Greifbereichs", which was flatly false at mid-band radii.

**F2:** „hebe an" after „Greife" gains 0 mm at every edu6 radius, because `_execute_pickup` already ends AT the hover and the hover is already clamped at this arm's ~0.0655 m top-down ceiling. It now publishes nothing and logs the true cause, and deliberately CANNOT raise F1's refusal — a maxed-out lift is legitimate and aborting would break „Greife" → „hebe an" fleet-wide. Its step 1 (`_solve_or_raise` on the CURRENT pose) is preserved verbatim: that is what refuses a lift from outside the strict-vertical family or below the table. **The three "rise as high as this arm can" bisects are now ONE helper** (`_max_reachable_rise`) — three copies is precisely how the approach copy grew a grasp-specific warning that `lift` then emitted about a lift.

**F3, the one that was escalated rather than fixed — and the premise that was backwards.** The brief proposed per-profiling `LINK_RADIUS_M + ZONE_MARGIN_M` (0.05 m) *downward* for the smaller arm. Measured against the edu6 collision meshes (URDF + STLs, 326 configurations: HOME + 175 strict-vertical grasp poses + 150 random in-limit), the max distance from any MOVING-link mesh vertex to the nearest `link_points` sample — exactly what the Minkowski "fatten the obstacle, test link centres" argument requires — is **link6 83.6 mm** (the 80×117×67 mm gripper housing, whose body spreads far off the tool-axis centreline that gets sampled), then link2 64.7, link3 48.7, link4 43.3, fingers 39.7, link5 38.7, link1 37.9, End_effector 17.0. The guard is therefore already **33.6 mm UNDER-covered on this arm**, and shrinking it would widen a real gap on the very link that carries the student's object into the obstacle. Raising it to 83.6 mm is equally wrong: a 10 mm drawn box would inflate to 177 mm across a measured 176 mm pick band, so every in-band zone would refuse the whole band and the feature would cease to exist. Left unchanged, both directions flagged as Rule §2 collision-margin decisions for the user, with the consequence recorded (a zone protects the LINKS but the HOUSING can clip by ~34 mm; backstop is the servo current limits; **rig gate R7 decides**) and the numbers pinned by `test_path_guard_inflation_is_not_secretly_shrunk` so neither constant nor measurement can drift silently. What *was* fixed is the diagnosis: `link_points` samples the arm's fixed base column (config-independent indices 0-5 on edu6 out to 26 mm — and **eleven** on the OMX, 0-10 out to 98 mm, because they sit on the joint-1 axis, so the OMX brick zone is 4× taller), meaning a 10 mm box near the base contains an arm point in every pose; every rung's legs start at `q_start` and end at `q_end` and `segment_blocked` samples both endpoints, so the ladder is provably hopeless. `_static_overlap_refusal` short-circuits it AFTER the direct rung (leaving that fast path untouched) with a German message naming the robot and the 5 cm inflation instead of „bitte das Ziel verschieben". Permitted motions are bit-identical on both arms; only the diagnosis changed.

**F4:** all four „Kein Greifziel — bitte „finde …" benutzen …" sites raised the same message for four different causes, i.e. it told a student who had done exactly those three things to do them, while the true reason („außerhalb des Greifbereichs") was a `[WARNUNG]` log line only. `find_object` now records WHY on `ctx.last_find_failure`, cleared on a successful find, and „nothing found" vs „never searched" finally differ. The out-of-reach wording is also direction-CORRECT now: `_out_of_reach_reason` probes the real solver along the target's own bearing (80 closed-form solves, once per failed find) to distinguish too-near / too-far / wrong-bearing — the old single text told a TOO-NEAR cube to move nearer. Fail-safe: no solver, a raising solver, or a degenerate target falls back to the direction-neutral text, which is true in all cases.

**F5:** `SimPerception` caps each type at `len(recipe.tag_ids)` (2 for the shipped „Würfel") and assigns ids by PLACEMENT ORDER — the caller's `tag_id` is ignored entirely (verified by reversing the sent ids: nothing changes). Its overflow warning went to `_logger` only, so a 3rd cube placed in plain view inside the reach band never became a detection and the student was told „Kein „Würfel" SICHTBAR". `physical_ai_server._warn_sim_objects_beyond_tag_capacity` now emits one German `[WARNUNG]` through `_emit_workflow_status`'s `log_message` — the same sink `ctx.log` uses — naming the placed count and the real capacity, best-effort so a diagnostic never blocks a start.

**F7** is a deliberate non-change with a test: `sim_held_floor_rad = 0.05` on edu6 is inert by construction (a close is only classified as such below 1.5, the band is 0.0…1.75, so `commanded + 0.19` always beats the floor). The FIELD is live on the OMX, and dropping edu6's override would inherit the OMX −0.1 — equally inert, but a negative number on a gripper that never goes negative. **F8** closes the previous section's residual 3: `_set_follower_torque` discarded `res.message`, so the driver's specific German reason (e.g. a joint parked on the position-map edge, which points at a hand-guide habit rather than a cable) reached the container Protokoll but never the Roboter-Studio toast. The bool return is unchanged across 5 call sites and 4 test doubles; the reason is stashed (cleared as the method's first statement, written only on failure — the driver answers a literal `'ok'` on success, which must never reach a toast) and appended at all five German-composing sites. OMX byte-identity is proven, not asserted: the helper returns `''` unless `message` is a non-empty string, pinned against `''`, whitespace, `None`, `0` and a bare `object()` versus the literal pre-change string.

**Five premises in the round's own brief were WRONG and are worth recording**, because four of them would have made the fix worse: F3's shrink direction (inverted, above); F3's static-link-point half is not edu6-specific but **4× worse on the OMX**; F1 is not edu6-only (the OMX has the same sliver); F3's "18.3 % of grasp targets" is placement-dependent (a 10 mm box at r = 0.08 swallows **29.1 %** of 5368 reachable grasp columns — magnitude holds, the number does not); and F3's "every zone ≥10 mm tall hard-refused" is right at the sweet spot but the real bound is ~9 mm (a reroute needs `drawn_top + 50 mm inflation + 5 mm eps ≤ reachable cruise ≈ 63.8 mm`; 134 working reroute geometries exist with tops up to 10 mm at reach 0.09).

+39 tests (728 → **767** passed, 4 skipped). **Mutation-verified 27/27**, with byte-identical sha256 restores after each of the 27 runs — including "inflation shrunk", which the new pinning test kills. One mutation initially SURVIVED (`_solve_or_raise` → `_try_solve` in `lift`): nothing in the suite covered it, so `test_lift_still_refuses_a_pose_the_solver_cannot_reproduce` was added. **OMX and shared-path equivalence was proven by differential execution** rather than argued — the literal old algorithms reimplemented and diffed over dense sweeps: OMX roll=0 (250 µm steps) 956 poses **0 differing joint outputs, 0 newly accepted**, 2 newly refused (both old-lift ≤1.875 mm); OMX roll=π/2 239 poses, 0 differing, 1 newly refused; edu6 685 poses, 0 differing, 19 newly refused (all old-lift ≤1.875 mm). `_reachable_release_clearance` came back **max |delta| = 0.0e+00 with identical logs** across 1009 radii on both arms including a below-table target. The differential harness caught a bug in ITSELF (a dropped `ctx.log` in the reference implementation), which is how the log comparison is known to be real.

### Unreleased, 2026-07-26 — edu6: the torque-on edge margin was a probability argument, so a POST-ENERGISE ABORT now backs it up

The edge guard shipped earlier the same day (next section) refuses a torque-ON transition while any joint rests within 40 ticks of the tick-0/4095 map edge. An adversarial audit's verdict on it was right and worth acting on: **the guard narrows the race but cannot close it.** The wrapped error only forms if `present` crosses the boundary BETWEEN the goal-seed read and the moment the servo applies `Torque_Enable`, and that window is not bounded by anything we control. Re-derived independently from `build_packet` byte counts at 1 Mbit/s 8N1 rather than taken from the audit: sync_read request 15 B + 7 × 8 B status replies + seed sync_write 64 B + torque sync_write 22 B = **157 bytes = 1.570 ms** of pure wire time, which would need **38.35 rad/s** to cover the 40-tick margin — nothing can. But that figure excludes per-servo `Return_Delay_Time`, pyserial's byte-at-a-time `read(1)` header hunt, 1 ms CDC-ACM USB frames through usbipd/`vhci_hcd`, and GIL/container scheduling, all unbounded; at 20 ms the same margin needs only **3.07 rad/s**, i.e. one WSL2 stall plus a hand on a free-spinning roll joint. The audit's numbers reproduced exactly. Sven gave Rule §2 sign-off for the fix the bench tool had already proved empirically — it caught the real runaway and cut torque after **3.7°**.

**What shipped.** Immediately AFTER writing `Torque_Enable = 1`, `set_torque` calls the new `_verify_after_energise_locked`, which re-reads `Present_Position` once and — if any servo's own naive `goal − present` is going the long way — writes `Torque_Enable = 0` again before doing anything else: no logging, no message building, no lock juggling, and no allocation (the payload is the module constant `_TORQUE_OFF_PAYLOAD`). That caps a runaway at a few ticks **regardless of how long the pre-torque window turns out to be**, and it believes no flag. Measured/derived abort latency: **0.93 ms** of wire + CPU floor (0.710 ms for the 71-byte read, ~1.8 µs for the 7-servo verdict, 0.220 ms for the 22-byte torque-off write) = 0.19 ticks (**0.02°**) at `SEED_SPEED_STEPS` and 2.6 ticks (**0.23°**) at `GOAL_SPEED_CAP_STEPS`; add 5 ms of scheduling each way and it is 0.19°/2.73°, add a pathological 20 ms each way and it is still 0.72°/10.2° against the 360° it prevents.

**The threshold is definitional, not tuned — which is the part worth reading.** The check has to separate two populations. The legitimate one is the EEPROM clamp pull-in: the servo clamps `Goal_Position` into its `Min/Max_Position_Limit` window, so a limp joint resting OUTSIDE its window is genuinely pulled to the window edge (the documented gentle `SEED_SPEED_STEPS` creep). Enumerated over all 4096 readings × 7 designed windows, the worst such distance among the readings the edge guard permits is **2008 ticks** (joint2 or the gripper at tick 40), and with the edge guard DISABLED (margin 0, the documented rollback) the supremum is exactly **2048**, at tick 0/4095. The wrapped population is `4095 −` the ticks travelled inside the read→write window, i.e. ≥ **3443** even at an absurd 20 rad/s held for 50 ms. `TICKS_PER_REV // 2 = 2048` with a **strict `>`** therefore sits above the legitimate supremum — it cannot reach it, guard enabled or not — and 1395 ticks below the wrapped infimum. And it is not a felt number: `|error| > TICKS_PER_REV/2` is algebraically identical to `TICKS_PER_REV − |error| < |error|` (verified over all 4096 values), i.e. "the naive path the servo is taking is strictly longer than the true short way round" — the exact signature of the defect. Both forms are implemented, and the pair is not redundant despite coinciding at the default: the env knob may be lowered to 401 for bench sensitivity, and below 2048 a bare magnitude test would start flagging ordinary pull-ins, which are by construction already the short way.

**Getting the ACTUAL goal, without extra bus traffic.** Because of that clamp, the number the servo's error is computed from is NOT the tick we wrote. `_seed_goal_from_present_locked` now returns `{sid: EFFECTIVE goal}` (the write clamped into the servo's EEPROM window) instead of a bool, computed with the same `fb.position_limit_window` call `probe_bus` already HARD-GATES the plugged arm against to ±1 tick — so the model is accurate to ±1 tick against a 2048-tick threshold at zero bus cost. The alternative, reading `Goal_Position` back, would cost 7 `read_u16` round trips, or one 16-byte block read spanning undocumented registers 50-54, on the untested register span, at the exact moment the arm might be running away. It was rejected for that reason, with the one thing it would have bought recorded as a residual: a seed `sync_write` LOST on the wire is invisible to a computed model, and SYNC_WRITE takes no reply.

**It is deliberately NOT gated on the OFF→ON transition** the edge guard needs, and that is safe for a specific reason: it judges MEASURED motion rather than a park position, so a torqued joint holding at tick 4094 reports `goal − present` ≈ 0 and passes — the jogging regression correction #1 of the previous section exists for cannot come back. That ungated placement is exactly what covers the two residuals that correction left open: a `_torque_on` flag left optimistic by a brown-out shorter than `READ_FAIL_STOP_S` (or one whose latch already cleared), and an already-torqued joint on the seam whose dither straddles it while a redundant torque-on re-seeds the goal.

**Where the audit overclaimed.** It said the same fix also closes "a joint forced across the edge while ALREADY torqued". It does not, and cannot: there is no torque-on event for a post-torque-on check to hang off. Only a continuous watchdog in the 50 Hz read loop — comparing the live goal against `present` every tick — would see it, which can stop motion mid-trajectory and is therefore a larger Rule §2 step that was NOT taken. Assessed and left as a documented recommendation: it would cost no extra bus traffic (the read loop already reads position; the goal is host-side state), ~30 lines and ~8 tests, and its open design question is the RESPONSE — re-seeding `goal = present` stops the joint in place and keeps a backdriving arm up, whereas dropping torque collapses it. The case also self-limits: any later torque-on re-seeds `goal = present` and thereby CURES the runaway, so its exposure ends at the next jog.

**Cost and failure modes.** Exactly ONE extra `sync_read` (**0.71 ms**) on a healthy arm; torque-on is per boot, per hand-guide „Beenden", per touch-off finish and per `WorkshopJog` service call (confirmed at the call sites — `_set_follower_torque` issues the ROS call unconditionally at `physical_ai_server.py:3354`), never per 50 Hz tick. `POST_ENERGISE_READ_ATTEMPTS = 2` gives one bounded retry, because de-energising on a single dropped CDC-ACM reply would collapse a backdriving arm — the misses `READ_FAIL_STOP_S` exists for are real. A persistently silent servo, or a raising read, aborts with kind `'read'` (a bus problem, so the boot path keeps retrying it); a wrong-way verdict wins over a partial read, since it is the actionable one. An abort forces `_torque_on = False` inside the bus lock so the write loop is gated off immediately, drops the trajectory OUTSIDE it (`_traj_lock` is never nested inside `_bus_lock`, and that order is preserved), and records kind `'wrongway'` — carried by the `SetBool` reply. `PHYSICAL_TORQUE_REFUSALS` + `BOOT_PHYSICAL_REMEDY_DE` are now the ONE place declaring which refusal kinds describe a physical state, so `edge` and `wrongway` both skip the retry rail and the „Kabel und 12-V-Versorgung prüfen" wording that would misdiagnose them. `EDUBOTICS_EDU6_TORQUE_ABORT_TICKS` is compose-forwarded with **both** ends fenced — the sibling `EDGE_MARGIN` knob only needed one: `0` disables, below 401 (at or under the boot plausibility band) would abort exactly the pull-in the boot probe deliberately accepts, and above 4095 exceeds the largest error a 12-bit register can express and is silently dead. Both refusals fall back to the default with a `[WARN]` naming `0` as the real disable value.

30 new deps-free tests (664 → **694**): the wrapped-error abort proven to reach the BUS (`Torque_Enable` written 1 then 0 on all seven), the German wording with the joint/goal/position evidence, the failed-torque-off branch that tells the student to pull the 12 V plug, the threshold's definitional equivalence pinned over all 4096 values, the legitimate-pull-in supremum enumerated at 2008/2048, the wrapped infimum, the `wrapped < naive` half proven load-bearing at a lowered threshold, unplaceable ticks, the healthy path costing exactly one extra read, the EEPROM-clamped effective goal, the ungated-transition case, torque-off never running the check, the one-retry-then-abort read behaviour, a raising read, verdict precedence, the boot branch with its retry budget intact, ordering (seed → `Torque_Enable` → verify, de-energise before everything), the env knob's two fences, the zero rollback and the compose forward. **Mutation-verified 23/23** — one survivor found and killed on the first pass: dropping the `wrapped < naive` condition changed nothing at the shipped threshold (the two are algebraically identical there), which is precisely the "free simplification" the added lowered-threshold test now blocks. One robustness fix came out of writing the matrix rather than the design: the position DECODE now sits inside the same `try` as the `sync_read`, because a short/garbled reply raising `IndexError` there would have escaped to `set_torque`'s bare `except` and left the arm **energised** with no diagnosis — the one outcome the method exists to prevent (mutations M9 and M9b pin both halves).

### Unreleased, 2026-07-26 — edu6 Q1b answered on hardware: the STS position loop is NOT wrap-aware, and the torque-on edge guard that closes it

The first powered act on arm EDU6-0001 was the test the last three sessions kept deferring, and it came back positive: **the Feetech STS position loop computes its error as a naive `goal − present` over the 0..4095 register, so a goal and a position on opposite sides of the 4095/0 boundary make it drive the LONG way round.** Measured hands-off with torque verified on: joint6 parked at tick 12 (−178.95°, 12 ticks from the map edge), goal deliberately set to tick 4090 and read back to confirm — 18 ticks away the short way, 4078 the long way — and the observed sequence was 12 → 22 → 33 → 43, i.e. INCREASING, at a constant ~200 steps/s starting 0.10 s after torque-on. It stopped at +42 ticks (3.7°) only because the bench tool cut torque; nothing in the servo would have stopped it short of a full revolution, and the gripper wiring runs through joint6. Two earlier runs that showed a clean hold at 8 and 12 ticks from the edge tested nothing — both had `goal == present`, i.e. zero error, which cannot answer this question; a third, earlier 1192-tick runaway that had been written off as possible hand interference is vindicated by this result.

The production exposure is the **torque-on transition only**, because `set_torque(True)` seeds `Goal_Position = Present_Position` read a few milliseconds earlier: on a joint resting a tick or two from the boundary, ordinary sensor dither (0.09° per tick) leaves the seed on one side and the position on the other and the error jumps from ~0 to ~4095. Commanded trajectories are immune (they interpolate in radians and `rad_to_tick` clamps to [0, 4095], so tick travel is monotonic and never crosses the boundary), boot-home interpolates monotonically from the measured pose, and autonomous grasping never parks joint6 outside ±90° (the jaw fold) with `q4 ≡ 0`. What made it invisible until now is that joint4 and joint6 keep full-circle EEPROM windows `(0, 4095)` under the keep-±180° decision, so the boot plausibility band is a documented no-op on exactly the two joints that can reach the map edge — and §6.3 had already measured that they can (J6 swept −178.1°→+179.7° by hand).

**Fix A shipped; fix B stays dropped.** The driver now REFUSES every torque-ON TRANSITION while ANY joint rests within `EDUBOTICS_EDU6_EDGE_MARGIN_TICKS` (default 40 ≈ 3.5°, compose-forwarded, 0 disables as the one-variable rollback) of tick 0/4095. It sits inside `_seed_goal_from_present_locked`, i.e. at the single torque choke point and BEFORE any register is written, so it covers boot AND the `/edu6/set_torque` + legacy-alias service that hand-guide's „Beenden" calls — hand-guide being torque-off by design is the single most likely way a student leaves a joint there, and a guard only in `probe_bus` would have missed it entirely. Torque-OFF is never guarded. `probe_bus` carries the same check as well, on purpose: it fails BEFORE any ROS entity exists, prints straight into the GUI Protokoll and self-heals through `main()`'s 5 s probe retry, whereas `start_boot_home` runs exactly once — letting the refusal surface only there would leave the arm limp for the session. A refusal records `(kind, german_message)` on the node so the SetBool reply carries the reason and the boot path reports it INSTEAD of its „Kabel und 12-V-Versorgung prüfen" wording (which would have sent the student diagnosing the wrong thing) without burning its three retries, since an edge park is a physical state a 1 s retry cannot change. The margin is sized for the read→write window rather than the dither alone (1-2 ticks): a hand still on a free-spinning roll joint at several rad/s covers ~16 ticks in 5 ms, so 40 ticks is ~20× the dither trigger and ~2× that hand case, while costing the outer 3.5° of a full-circle joint's range at the transition only — jog, replay and hand-guide keep the full ±180°. It cannot collide with R9's 107-tick innocent-excursion budget: that band measures distance OUTSIDE a designed window while this one measures distance to the REGISTER edge, and R9's own evidence is that a released limp arm settles within ~7° (~80 ticks) of tick 2048 — half a turn from either edge. The ±170° EEPROM trim (fix B) remains dropped: it is the same mechanism from the hardware side and worth having as defence-in-depth when the arm is next jigged, but it needs two EEPROM registers plus `JOINT_LIMITS_RAD` in three sites and two no-drift tests, and fix A ships with no bench work at all.

**Same-day corrections, after an adversarial audit of fix A found it correctly placed but over-inclusive and mis-justified** (all three were blocking):

1. **The guard now fires ONLY on the OFF→ON transition** (`self._torque_on and not self._bus_fault`). It had no notion of a transition, and `workshop_jog_callback` asserts `_set_follower_torque(True)` on EVERY jog — so any jog target beyond ±176.5° on joint4/joint6, inside the URDF window `WorkshopJog` accepts, refused; `_MANUAL_TORQUE_FAIL_LIMIT` = 3 of those then produce „Arm konnte wiederholt nicht verriegelt werden … Umgebung neu starten", a misdiagnosis (the arm IS locked) whose remedy `probe_bus` refuses at the same tick. It is a false alarm because the wrapped error needs `present` to cross the seam between the seed read and the write, and a torqued joint is tracking a monotonic tick goal our own write loop set — it cannot cross, and the seed it gets is the goal it already holds. The `_bus_fault` half is deliberate: `_torque_on` is a BELIEF, not a reading (a 12 V brown-out drops real torque without touching it), so the guard re-arms exactly while the read loop cannot see the arm. Residual, honestly: a dropout shorter than `READ_FAIL_STOP_S` or one whose latch already cleared still leaves the flag optimistic.
2. **The derivation's justification was FALSE, so the predicate is DELETED.** `full_circle_joint_indexes()` claimed a trimmed window is immunised because the servo clamps `Goal_Position` into it. **The clamp bounds the GOAL, not the PATH**: trim joint4/joint6 to ±170° → window (114, 3982); a joint hand-parked at tick 4095 seeds goal 4095 → clamped to 3982; if `present` crosses to tick 2 the naive error is 3980 ticks = **350°**. (The 400-tick plausibility band cannot see that park either — 4095 is only 113 ticks outside.) The fix is to stop deriving a subset and check **every** joint. That cannot over-refuse: a near-edge reading on a joint whose window is clear of both register ends is ≥756 ticks OUTSIDE it (joint1 ≥984, joint5 ≥756, gripper ≥841 at the shipped margin) against R9's 107-tick worst innocent excursion, so at BOOT the plausibility band already refuses every one of them — redundant, not additive — while on the service re-torque path (no band) it refuses exactly the states where the servo would pull the joint 66°+ to its clamp edge. It ADDS the in-window near-edge readings the band is blind to: joint4/joint6 anywhere, plus **joint2 (`hi = 4095`) and joint3 (`lo = 0`)** — the J2/J3 coverage Sven asked for. Measured against the real solver rather than argued: over **16,136** `Edu6IKSolver` solutions spanning the whole reach annulus (r 85–225 mm × 3° bearings × z 15–120 mm × 4 rolls) the closest any joint comes to a register edge is **367 ticks** (J3 at −147.8°), 9× the margin — so autonomous grasping and boot-home can never trip the guard; only jog, hand-guide and replay reach the outer 3.5°. Bounded consequence there, unlike the roll joints: the shoulder/elbow are structurally interfered at ±180°, so the wrong-way command (goal clamped ~2048 ticks ≈ 180° away) stalls against `Max_Torque 800` rather than completing a revolution, and at BOOT a J2/J3 wrap lands 2043-2048 ticks outside the window where the band catches it anyway — the exposed path was the service re-torque.
3. **`EDUBOTICS_EDU6_EDGE_MARGIN_TICKS` had inverted polarity and no upper bound.** Measured: 2048 / 4000 / 4096 / 999999 all refuse 4096 of 4096 ticks — a mid-range arm could never torque on. Its sibling `EDUBOTICS_EDU6_BOOT_POS_TOL_TICKS` documents "≥ 4096 disables" (large = permissive), so an operator carrying that habit over would BRICK the arm. Anything ≥ `TICKS_PER_REV // 2` now falls back to the default with a `[WARN]` naming 0 as the real disable value, and the polarity is stated explicitly at the knob.

Also corrected: the runaway does **not** run "at the commanded speed cap". On the service path it runs at `SEED_SPEED_STEPS` = 200 steps/s = **0.307 rad/s ≈ 20.5 s per revolution** — `_torque_cb` clears the trajectory and `_write_targets` is gated on a non-empty buffer, so nothing replaces the seeded goal or its `Goal_Speed`; only the boot path overrides it, ~20 ms later, with the boot-home glide. (The bench trace already showed ~200 steps/s; the code comments and CLAUDE.md said 4.36 rad/s.) A ~20 s creep is interruptible, which changes the mitigation calculus.

17 new deps-free tests (642 → 659), then 5 more for the corrections (→ 664): the refusal, the German wording naming the joint, the no-nuisance mid-range case, both band boundaries, the every-joint scope, the trimmed-window NON-exemption with its 3980-tick arithmetic pinned, the OFF→ON gate (incl. the jog sequence that broke), the bus-fault re-arm, the `_torque_refusal` reset, torque-OFF never being blocked, the read-failure fail-safe, unplaceable (negative/over-range) ticks, both service entry points, both boot branches, the env knob incl. its brick ceiling, and the compose forward — with the torque methods AST-extracted and bound onto a stub node so the behaviour (not a source grep) is what is asserted. **Mutation-verified**: 11/11 on the original change, plus the 6 survivors the audit found now killed. Two pre-existing tests changed meaning on purpose: `test_full_circle_window_cannot_refuse` (band inert + edge guard refuses), and `test_position_at_a_hard_stop_still_boots`, which had been using out-of-register ticks (4494) to represent "resting just past the stop" — impossible in a 12-bit register, and refused by the every-joint edge check as an unplaceable reading. Also corrected in the docs: rebuilding the arm at tick 2048 does NOT move the ±180° map edge — that edge is at joint ±180° for EVERY `Homing_Offset`, since the joint angle derives from `Present`; build-at-2048 only relocates the magnet seam. **The only complete hardware fix for a full-circle joint is a MECHANICAL stop limiting travel below 360°** — a recommendation for a future arm revision. Residuals recorded, not closed: a joint forced across the edge while ALREADY torqued is outside any torque-on guard (as is the optimistic-`_torque_on` window above) — the recommended next step for both is a post-`Torque_Enable` re-read + immediate torque-off when the naive error is large while the wrapped distance is small, which caps any runaway at a few ticks regardless of the timing race but is a NEW software guard needing Rule §2 sign-off; and the server's `_set_follower_torque` reads only `res.success`, so the German reason reaches the Protokoll but not the Roboter-Studio toast **(that one was CLOSED the same day as F8 — see the sim-sweep section above)**. **(That recommendation SHIPPED the same day — see the section above; note it does NOT cover "forced across the edge while already torqued", which has no torque-on event to hang off.)**

### Unreleased, 2026-07-26 — edu6 §8.4 blind-spot closure: the reroute ladder was structurally dead

A zero-trust re-verification session. Everything the 2026-07-25 handoff claimed was re-derived from the code, the registry and the vendor URDF rather than read: the baked kinematics match the external `follower_arm_modified_final1.urdf` exactly (all 10 origins/rpy, 6 axes, 6 limits) and the in-repo twin URDF is joint-identical to it; `position_limit_window` reproduces the live arm's seven EEPROM windows and the §6.4 sign-flip cost table exactly; the J6 fold bound is **max |q6| = 90.000000°** over 78,660 solved targets, `solve()` truly ignores `seed` (0 differences across seeds up to ±180°), 4,000 chained grasps peak at 89.98° with no drift to the map edge, `roll_from_joints` round-trips exactly on edu6 and is the identity on the OMX to 4.4e-16, and the fold's value is 178° vs 358° of worst wrist swing. **The published `:latest` images were verified straight from the GHCR registry** (anonymous token → manifest → the small COPY layer, no multi-GB pull): all three carry `revision=9cd43c23`, and `edu6_arm_node.py`/`feetech_bus.py` inside `open-manipulator:latest` are byte-identical to the repo with no later layer overwriting them.

That pass also found the handoff's own Step-1 hash for `edu6_ik.py` was the **Windows CRLF worktree** hash — that file is `text=auto` (unlike the two driver files, pinned `eol=lf`), so the Linux-built image carries the LF hash; following the doc literally reports a false mismatch.

Then the real finding. `_FakeIK6` in `test_dof_n6.py` has no `solve()`, so every n=6 test proved WIDTH plumbing and no convention or geometry — the same gap that hid the Cartesian-jog wrist mirror. Driving `path_guard` through the REAL `Edu6IKSolver` exposed that **all four of the reroute ladder's geometry constants are OMX-sized heights/radii, and on edu6 they are not suboptimal but UNREACHABLE** — an unreachable via candidate makes its whole rung unable to return any route, so every zone-blocked transit silently fell through to the German „Kein sicherer Weg" refusal. Measured: edu6's top-down TCP ceiling is ~0.065 m (joint5's +110° relief binds, not the 2R annulus), giving **0/144 solvable base-swing via candidates against the OMX grid's 144/144**, and no reachable cruise height for even a perfectly FLAT zone. `_TOOL_CLEAR_M` turned out to be specifically "how far the lowest TOOL sample sits below the EE frame" — 0.04 m of appended tool-tip samples on the OMX, exactly **0 on edu6**, whose EE frame IS the fingertip TCP — so the OMX 0.05 m demanded 50 mm of headroom this arm does not have. Fixed on the established profile seam: four new `ArmProfile` fields (`safe_travel_z_m`/`tool_clear_m`/`swing_heights_m`/`swing_radii_m`) stamped onto `WorkflowContext` and read through `path_guard._safe_travel_z` & friends, `None` → the module constant, so OMX and every profile-less construction stay bit-identical. edu6's values are measured, not guessed: cruise 0.06, tool-clear 0.0, heights (0.03, 0.05, 0.02), radii (0.14, 0.18, 0.10) → base-swing recovers 64/144.

Second defect in the same file: `plan_safe_route`'s `roll=None` fallback took the roll JOINT as the solver's `roll` argument — the exact defect class fixed in the jog on 2026-07-25, in the one site that fix did not reach, measured at an **80° via-wrist mirror** for a `q_end` wrist of 40°. It is reachable through `safe_move`'s two roll-less callers (`motion.home`, `go_to_observation_pose`), both of which happen to end at a wrist of 0 where the buggy and correct rolls coincide — so latent, not live, until any non-zero wrist reaches it. Now `_m._roll_arg(ctx, q_end)`; proven bit-identical on the OMX (its `solve` already normalises roll — worst joint diff across −360…360° is exactly 0.0).

New slice 2e in `test_dof_n6.py` (9 tests) drives path_guard, SimArm and the geometry accessors through the real solver and the real registry profile, deliberately including CALL-SITE guards (recording what `_plan_base_swing`/`_plan_lift_and_travel`/`plan_safe_route` actually ask for) because accessor-only assertions would still pass if the consumption sites kept reading the module constants. **Mutation-verified: 7 reverts, 7 failures.** Also confirmed correct-and-now-guarded: `link_points` really is world-framed (a π-rotated twin box does not block) and SimArm's radian gripper band classifies an edu6 close/open/miss correctly against the per-object held threshold. Cosmetic: the boot log said „Alle 7 Servos gefunden (STS3215)" on a deliberately mixed-model arm. Suites 723 passed/4 skipped server (was 714), 642 deps-free, compileall clean.

### Unreleased, 2026-07-25 — edu6 pre-bench audit + R6 signs cleared on the real arm

Two threads. **On the bench (read-only throughout — ping and read only, no write, no torque, no EEPROM touched): R6 cleared.** All seven direction signs are the baked default (+1), so `EDUBOTICS_EDU6_JOINT_SIGNS` stays unset and the existing provisioning stands — no re-jig, no re-provision. The strongest instrument was **limit-impossibility**, which needs no accurate pose and no judgement call: a flipped sign means the true angle is the negative of the reading, and where that lands outside the joint's own URDF window it is physically impossible (J2 +78.3°, J3 −152.2°, J5 +118.9°, gripper +0.4° — all impossible negated). J1 and J4 were settled by absolute direction tests after two early "CCW sighting along the link" readings gave *wrong* answers: that phrasing silently inverts if the operator stands at the other end, so bench instructions now use only descriptions that cannot invert („the fingertip moves LEFT/RIGHT", „looking down at the table"). J6's sign is deferred and free to flip (symmetric window ⇒ no re-provision) and reveals itself at the first tag-aligned grasp, merging with the owed `GRASP_ROLL` jaw check. Q1 answered YES — J6 swept −178.1°→+179.7° and J4 accumulated 227°, so the ±180° map-edge residual is REACHABLE, not theoretical. Incidental: J5 reached +119.2°, past its +110° software limit (the software limit binds, not the mechanism), and the 400-tick boot band was validated by hardware — at rest J3 sits 60 ticks (5.3°) OUTSIDE its designed window, which under the original 114-tick band was 4.7° from refusing „Umgebung starten" on a completely healthy arm.

**In the code: a 9-defect pre-bench audit**, found by re-deriving the uncommitted sessions 2-4 work from scratch instead of reading its claims; two were live edu6-only software defects that had never run on hardware and were invisible to a green suite. (1) The **Cartesian jog mirrored the wrist**: `roll` and the roll JOINT are the same number on the OMX (`theta5 = roll`) but not on edu6 (`q6 = fold(wrap(π − roll))`), so both "move the tool, keep the current wrist" call sites got `−q6` back and spun the wrist up to 178° on every X/Y/Z step, rotating a held object with it — fixed by giving both solvers `roll_from_joints()` (OMX: identity) and pinning the roll joint after the solve. (2) The **seed-relative J6 fold was reverted**: measured through the real solver it reaches exactly ±180° within two grasps (the seed is the previous grasp's own answer, so the rule feeds its output back in) while the worst swing stays 178.9° either way — only the mean moved 60°→49°, not worth trading a bounded joint for; the fold reference is fixed at 0 and `solve()`'s "seed does not change the solution" contract holds again. Plus: `set_torque(True)` now seeds `Goal_Position = Present_Position` before energising (the servo otherwise drove to its stale RAM goal at up to 4.36 rad/s the instant torque returned) and fails the torque-on on a failed read; boot torque-on retries 3×; the boot-home verifier yields the command rail via a generation counter so a jog/workflow taking over is never fought; the boot plausibility band was re-sized 114→400 ticks and made env-tunable (a wrap lands ≥795 ticks outside every detectable window, so tolerance costs no detection power while a limp arm resting past a stop no longer refuses a healthy boot); the read loop was split so a raise in `_publish_joint_state` can no longer kill the thread while the write loop keeps commanding; and `Present_Load` is published as `JointState.effort` (free — the 6-byte sync_read already spans it), which is what gives R4 and R6 numbers instead of guesses. Also settled by bench data: **the firmware computes `Present_Position = (Actual − Homing_Offset) mod 4096` — it WRAPS**, so the magnet seam never reaches our software and the only discontinuity our code sees is our own tick↔angle map edge at exactly ±180° from each joint's zero. That killed both the six-horn mechanical re-clock and the J2/J3/J4/J6 limit trim (full ±180° windows KEPT), and it means the J6 fold survives on new evidence — bounded wrist swing and never parking on the map edge — not the disproven "the reading flickers 4095↔0 and the servo slams the motor" rationale that was written into the code comment.

### Unreleased, 2026-07-24 — bench R1/R2 + mixed-model discovery (STS3215 + STS3250)

First hardware power-on. R1: the CH343P enumerates on Windows as `USB-Enhanced-SERIAL CH343 (COM5)`, VID:PID `1A86:55D3`, "Not shared" (Windows owns the port for bench provisioning), descriptor carries "CH343" → `_EDU6_BYID_MARKERS` covers it. R2 read-only register dump of all 7 servos (12.2 V, mode 0, Phase bit-4 already clear, Lock 1, addr48==addr16 confirming the power-on torque copy live, wide-open factory limits ⇒ never provisioned) surfaced the key finding: **the arm mixes servo models by design — joints 1/4/5/6/7 are STS3215 (Model 777), the high-load shoulder+elbow joints 2/3 are STS3250 (Model 2825)**, with correspondingly higher voltage/temp EEPROM limits (16 V/6 V/80 °C vs 14 V/4 V/70 °C). Both are STS-series (identical Protocol-1.0 framing, little-endian, sign-magnitude, 4096-tick — factory Max_Pos 4095 on all 7), so every register/tick path is model-independent; only the single-model `== 777` identity gate was too strict and would have aborted provisioning at servo 2 and refused to boot. Fix: `feetech_bus.STS_ACCEPTED_MODELS = {777, 2825}` + `STS_MODEL_NAMES` as the single source shared by all three identity checks (provision, `probe_bus`, `identify_feetech`); the provisioning record now stores each servo's ACTUAL model + name (traceability), never hardcodes 777. Tests 81 direct / 626 discover (mixed-model accepted, foreign model refused, per-servo record). Open bench decision carried to R4/R6: the tool's `PROTECTION_CURRENT=150` (≈975 mA) is likely below the STS3250 holding current — measure `Present_Current` at R6 before committing the final overcurrent floor (the sustained-overload safety at addr 34/35/36 is factory-set and independent).

### Unreleased, 2026-07-23 — pre-power-on Feetech audit fixes (Windows rig session)

Before the first hardware power-on, two Opus-4.8 auditors swept the Feetech chain: an adversarial line-by-line code audit (verdict: zero CRITICAL, but conditions) and an external protocol-research pass that confirmed EVERY register/framing claim in `feetech_bus.py` against the official Feetech protocol manual, the ST3215 memory table V3.7 and the official SDK (byte-for-byte reproduction of the manual's worked example packets; the addr16→48 power-on copy and the inverted Lock polarity are *verbatim documented*; LeRobot's baud table confirmed wrong at indices 5-7, vindicating the clean-room decision; acceleration unit corrected to 100 steps/s²·LSB). Fixes landed the same day, all deps-free-tested (suite 53→75, discover 598→620):

* **H1+H2 — provisioning fingerprint boot gate**: `probe_bus` now verifies every servo's EEPROM `Min/Max_Position_Limit` against the designed sign-aware windows via the NEW shared `feetech_bus.position_limit_window` (single implementation for tool + probe) and asserts `Operating_Mode==0` — an unprovisioned, RMA-swapped, wheel-mode or signs-drifted arm refuses to boot in German instead of boot-homing in a wrong frame at factory torque (a wheel-mode servo would have been a continuous-rotation runaway position limits can't stop). Consequence: flipping `EDUBOTICS_EDU6_JOINT_SIGNS` now REQUIRES re-provisioning.
* **M1 — offset semantics**: `Phase` bit-4 clear moved BEFORE the offset step (jig read runs under post-clear position semantics) + a FINAL all-servo jig re-verify after the last write; **H2 tool-side**: `Operating_Mode=0` write-verified; **research item 6**: `Response_Status_Level` normalized to 1 FIRST via an un-awaited repair pair (a level-0 servo acks no WRITE — provisioning would have crashed mid-run); torque-off is now verified (L5).
* **M2/M3/M5 — driver command-rail rails**: trajectories refused while torque is off (a message arriving mid-hand-guide glided the arm to a stale target at re-torque; re-torque also clears the buffer), refused whole on non-finite values (Python's min/max clamp NaN to the UPPER limit = limit-seeking command), and refused under a LATCHED bus fault — the read-miss hard-stop is now wall-clock (`READ_FAIL_STOP_S` 1 s; iteration counting silently stretched to ~8 s because an absent servo burns the scaled sync_read deadline), silences the write loop, and clears only on a full 7-servo read. `FeetechBus` gained `write_timeout=0.1` (L4 — a wedged CDC-ACM endpoint blocked forever holding the bus lock).
* **M4/L3 — scan diagnosis reachable**: the §5.4 cross-family hint now fires PRESENCE-BASED (`_set_cross_family_presence_notice`, Windows-side enumeration of the OTHER family when the family scan finds nothing) — the family-scoped attach meant the probe tokens were dead branches in the real flow; `partial:N` gets its own German sentence naming the answering-servo count. **L1**: new cross-tree no-drift pins (URDF↔driver joint limits via XML parse; profile HOME literal↔node).
* Left as documented residuals: L6 (marker overmatch), I1 (healthcheck post-boot liveness — same as OMX). R2 keeps: limits-frame probe (raw vs corrected — evidence strongly says corrected), Phase bits ≠4, 12-V voltage-limit defaults, power-cycle Lock/EEPROM persistence dump.

### Unreleased, 2026-07-22 — edu6_studio: the 6-DOF Feetech arm (all 10 layers)

The third robot profile landed end-to-end in one session (plan: `docs/plans/edu6-studio-arm.md`, kept until the rig gates pass). Twelve commits on `edu6-studio-arm`, PR-stack order 1→8 per the plan's §10, each independently green.

* **Geometry re-derived from a NEW CAD export** (`follower_arm_modified_final1` — supersedes the export the plan's §2 numbers came from): joint5 relieved to **−90°…+110° ASYMMETRIC** (Q6 resolved by hardware; `link5.STL` + `base_link.STL` changed), the gripper re-modelled as genuine radians (end_gear 0…2.0944 URDF / ~1.7857 physical; the ×0.01 finger mimic is visual-only — true 25.2 mm jaw/rad), joint6 x-offset +10.25 mm (fingertip 172.4 mm from the wrist centre). Fifth independent FK derivation: wrist axes intersect <2e-15 (exactly spherical), L2 0.101535 / L3 0.128200, working side −x URDF, max vertical-tool wrist 238 mm (binds at exactly 110°), GRASP annulus ρ 50-215 mm / HOVER 95-150 / DROP 70-170, grasp clearance ≥23 mm (new meshes), 13/160 random-config self-collisions persist (Q1 → R7). HOME derived: `[0, 0.70, −2.40, 0, 0.70, 0]` (tip 39 mm from the axis, gap 32 mm, θ5 non-degenerate on the relieved side).
* **PR 1-2 (the shared-product risk):** public `joint_limits`/`base_axis_x` IK seam; then the §16.4 four-slice DOF generalisation (2a `build_segment(velocity_limit=)` → 2b motion/trajectory ctx accessors + EXACT-width `extract_points` → 2c path_guard/manager/sim_arm → 2d node/Communicator + the pure `resolve()` identity hoist) — proofs FIRST (347-waypoint golden sim-workflow fixture + per-function characterization + n=6 legs against a test-local profile), OMX bit-identical throughout, two permanent width rails + a grep guard.
* **PR 3:** `workflow/edu6_ik.py` — closed-form strict-vertical, exact (planar constants derive at import from the baked chain), world frame = URDF rotZ(π), fingertip TCP, `q6 = wrap(π − roll)` keeps the shared roll formula AND the fleet-wide GRASP_ROLL 90° (the new finger frames absorbed §16.2's predicted 0°). 18-test suite incl. the URDF-XML-parsing independent oracle.
* **PR 4:** ArmProfile DOF-seam fields + the `edu6_studio` registry row (`data_robot_type='edu6_studio'` = its own config namespace) + `edu6_studio_config.yaml` + GUI mirror + compose `EDUBOTICS_ROBOT_TYPE` on open_manipulator + `collision_enabled=False` monitor-wiring skip + per-profile fixed catalog (same tags, radian close 1.0, band validation) + band-aware held-threshold + caps json geometry keys + cloud dual-width (7|8 by `robot_profile` tag; migration 035 + boot-probe column).
* **PR 5:** clean-room `feetech_bus.py` (NOT the 2022 SDK republish / LeRobot) + `edu6_arm_node.py` (50 Hz own-thread loops, ping-gated `/joint_states`, VOLATILE trajectory sub, torque alias, no-watchdog shutdown story, German 12-V diagnosis) + `identify_arm.py --protocol feetech` with cross-probe tokens + the `entrypoint_omx.sh` branch (Phase 4 shared) + parity `/usr/local/bin` root + env-guard list + `EDUBOTICS_EDU6_JOINT_SIGNS`.
* **PR 6:** `ARM_USB_IDS` family table (CH343P PID-pinned), family-aware scan/attach/by-id, `LAST_SCAN_NOTICE` German cross-probe sentence, profile-driven lone-camera role (scene!), the three PS allowlists.
* **PR 7:** React profile surfaces — `utils/armProfile.js`, `URDF_ASSETS` (edu6.urdf + 6.2 MB meshes shipped), profile jog rows (mm gripper), caps-driven annulus + sim grasp band; JogPanel/SimScene test harnesses gained Provider stores.
* **PR 8:** `tools/edu6_provision.py` (calibrate-once §6 order, explicit Lock polarity, read-compare-write, sha256 record commit point) + migration 036 `edu6_arm_records`.
* **Decisions this session:** Q1 jog-collision guard deferred to R7; Q2 hand-guide = TORQUE-OFF LIMP (user chose against the plan's compliant-mode recommendation); Q3 vendor sticker serial; Q6 resolved by the new URDF.
* Suites after landing: server pytest 701, GUI unittest 551, cloud 230, jetson 30, React vitest 318 + eslint clean, shellcheck 8/8, compose config, all four ps_* guards, local env-guard mirror. Goldens bit-identical. Rig gates R1-R10 entirely pending (no hardware touched).

### Unreleased, 2026-07-22 — edu6 adversarial-review fixes (record/replay tagging, twin yaw, cloud/doc cleanup)

Follow-up review pass on the edu6 branch, React-heavy: `RecordPanel` now tags every saved „Bewegung" with the rig's `taskStatus.robotType` (`data_robot_type` space — the cloud allowlist, NOT `robotProfile`) so edu6's 8-wide recordings stop 400ing; `RunControls.normalizeTrajectory` carries the fetched `robot_profile` through and REFUSES a cross-profile replay client-side with a clean German toast (absent tag = legacy omx_f) instead of the misleading „Aufnahme ist beschädigt." downstream; the 3D twin yaws its URDF-native edu6 model π (`URDF_ASSETS.edu6.yaw`, composed `Rx(-π/2)·Rz(π)`) so it renders in the world frame the sim objects live in (OMX unchanged — no yaw key), and `emitEndEffector` reports world coords by construction. Plus stale-comment fixes (`UrdfTwin`/`SimScene` profile-driven annulus + joint set), a misplaced `__main__` guard moved to EOF in `test_workflow_trajectories.py` (the whole dual-width class ran only under discover before), a spaces-mid-line reformat in `validators/workflow.py`, and the boot-probe counts in this file (12→13 tables, 6→7 column sets — 036 `edu6_arm_records`, 035 `robot_profile`). New tests: RecordPanel edu6/OMX tagging, RunControls cross-profile refusal, UrdfTwin edu6 asset-select + π yaw + world-frame `emitEndEffector`. Suites: React vitest 327 + eslint clean, cloud 230.

### Unreleased, 2026-07-10 — robot-type selection system (GUI-hardset `EDUBOTICS_ROBOT_TYPE` + ArmProfile registry + idle identity tick)

The React robot-type PICKER died; the robot type became a GUI-time, hardset decision. Plan: `docs/plans/2026-07-09-robot-type-selection-system.md` v3.2 (deleted on landing, per policy). Implemented by three Opus-4.8 agents (server/GUI/React) + main-thread interfaces/compose/docs, then deep-verified.

* **Two GUI-selectable profiles on OMX hardware:** `omx_full` (both arms, all tabs, keeps the mid-session LeaderToggle → RS via leader-disable, behaviorally identical to before) and `omx_follower` (follower-only kit; tabs Roboter Studio + Inferenz; toggle hidden, `:8769` bridge never constructed; GUI scan/rehydrate/start gates all leader-optional via `_hardware_ready`/`fast_rehydrate_arms(require_leader=False)`).
* **Interfaces:** `TaskStatus.msg` += `robot_profile` + `capabilities_json` (hasattr-guarded at every publisher); `SetRobotType.srv` + `GetRobotTypeList.srv` deleted (CMakeLists same-commit). Enum wire-ints untouched.
* **Server:** new `robot_profiles.py` registry (profiles differ only in id/label/`follower_only`/capabilities; geometry/HOME/gripper mirrored byte-identically from the still-authoritative `motion.py`/`sim_arm.py` constants, no-drift-tested; `build_ik()` is the consumed IK seam). Boot-init at the end of `__init__`: `operation_mode='collection'` FIRST, `resolve(os.environ.get('EDUBOTICS_ROBOT_TYPE'))`, `init_ros_params` try/except-DEGRADED (never raise → respawn loop), partial-communicator teardown. **Idle identity tick** (2 s own-group timer, 4 gates: mode flags / `_collision_active` / 3 s `_last_task_status_mono` belt / communicator) ends the "no steady idle status" era — identity + caps reach any browser ≤2-3 s. Rosbag ctor probe gained a 10 s ×18 retry (boot races the rosbag node); stale-session notice now waits for a real `/task/status` subscriber. The 4 dead `'Bitte zuerst den Roboter auswählen.'` guards reworded to the degraded-boot message. 3 unused ROBOTIS config YAMLs pruned.
* **React:** capability nav filter (explicit-`false`-only, SKIPPED when `jetsonConnected` — Training stays visible on Jetson), parse-once MODULE-scope caps cache (two live hook instances), adopt-guards, `requireRobotOrRedirect` cloud pass-through + wait-for-connection wording, HomePage `caps.recordable` gate + copy rework, Record/Inference first-load seeding waits for identity, LeaderToggle `has_leader===false` hide. **The two idle-tick companions:** `setTaskInfo` gated on `isRunning || task_info.task_name` (bare ticks would wipe the form every ~3 s — also fixed the pre-existing collision-tick wipe) and InfoPanel/InferencePanel editability flipped from the 1 s-silence detector to `phase===READY && !running` (ticks would oscillate-lock the forms). Picker artifacts deleted (`RobotTypeSelector`, `useRobotTypeRehydrate`, `uiSlice.robotTypeList`, `taskSlice.selectRobotType`, service-caller methods).
* **GUI/env/compose:** `EDUBOTICS_ROBOT_TYPE` is a MANAGED key emitted by both generators; `generate_env_file(robot_type=…, follower_only=None)` derives `EDUBOTICS_FOLLOWER_ONLY` BEFORE the leader-null guard; `_rs_set_leader_mode` forward AND rollback both carry `robot_type=` (first-ever test coverage); webview URL gains `?robot=<id>`; compose forwards the key to the server (student default `omx_full`, Jetson `omx_follower`). One-variable rollback: unset → `omx_full` = pre-feature behavior.
* Suites after landing: server pytest 625, GUI unittest 404, React vitest 237 + eslint clean, cloud-API 208, jetson 30, compileall/enum-parity/env-forwarding/interfaces mirrors green. Ships as: interfaces + server + manager images together + GUI `.exe`. Rig validation pending (see CLAUDE.md Known issues).

## Reconstructed entries (no CLAUDE.md section was ever written; summarized from git history)

### Unreleased, 2026-07-02 (`1a0f7d6`) — object catalog becomes ONE fixed hardcoded set

Replaces the v2.12.1 shipped-default + teacher-override design below: the named-object set is now a single `_FIXED_CATALOG` constant read via `fixed_catalog()` — no file I/O, no `edubotics_calib` override, no seed-healing — so a student's saved workflow resolves identically on every classroom PC. `tag_size_m` moved out of the catalog into the env (`EDUBOTICS_TAG_SIZE_M`, default 0.024, re-read per workflow start; the old baked value had made the env dead). `EDUBOTICS_OBJECT_CATALOG` dropped from compose; React sim fallback palette fixed to the real `wuerfel` key. Image rebuilds (server + manager) required.

### v2.12.1 (2026-07-02) — default object catalog

`2835214` ships a default object catalog (Würfel, AprilTag ids 20/21) baked into the physical-ai-server image (`workflow/object_catalog.py`), with a teacher-override `object_catalog.json` in the calib volume that wins when present, and self-healing of the legacy auto-seeded placeholder. `e5a81ad` bumps VERSION to 2.12.1.

### v2.10.2 (2026-06-30) — grasp-split blocks, sim world, no-go zones, P4 detection deletion

Phase 1 grasp-split Blockly blocks (finde / fahre über / senke / schließe / hebe an), Phase 2 quick-win blocks (text_join, live block highlight, forever, warte bis), Phase 3 server-side interactive simulation world (`workflow/sim_arm.py` + `sim_perception.py`), Phase 4 no-go zones + IK path-guard auto-avoid (`workflow/path_guard.py`, migration 033 `workflow_sim_scene`). **P4 detection-stack deletion:** YOLOX / colour / COCO / open-vocab detection, `onnxruntime`, `color_profile.py`, `coco_classes.py`, and `CalibrationCaptureColor.srv` were deleted — AprilTag named-object detection is the only perception path from here on.

### v2.10.1 (2026-06-27) — marker grasping rig-validated

First end-to-end rig validation of marker grasping („Greife Würfel"), including servo-15 live tag-yaw tracking. Drop-from-height + while-visible-loop reliability (reclaim, grasp-success detection, anti-spin). Cloud-training correctness + full-VLA fixes (A100 `train_vla`, per-policy profiles).

### v2.10.0 (2026-06-26) — marker-grasping pivot + calibration overhaul

The cloud-SAM3 / everyday-object grasp approach was dropped in favour of a fixed printed object set, each object carrying an AprilTag on a flat top pad → exact id + position + orientation from the existing detector, fully offline. Calibration precision overhaul (`EDUBOTICS_FORCE_RECALIBRATION`, SQPNP extrinsic solve, 20-frame intrinsics). Leader-gate stale-env fix (`leader_appears_active()` keys on live `/leader/joint_states`, never on the stale in-process `EDUBOTICS_FOLLOWER_ONLY`).

## Archived narratives (verbatim, newest-first)

## Recent changes — Roboter Studio dock UI + leader readiness gate + smooth trajectory replay (2026-07-02, v2.12.0)

Three independent, agent-verified changes to the Roboter Studio surface (React + physical-ai-server), shipped together. No new interfaces/migrations/Modal/env. Image rebuilds (physical-ai-manager + physical-ai-server) required. Durable invariants:

* **The Roboter Studio right column is now a tabbed, collapsible `RightDock` (`components/Workshop/RightDock.jsx`) instead of a tall stacked column that scrolled off a 1080p screen.** A vertical rail (Kamera · Steuern · Aufnehmen · 3D-Ansicht · Lernpfad · Debug) with the body showing **UP TO TWO panels at once** (resizable split) + a collapse-to-rail button; a **drag divider between the editor and the dock** rebalances Blockly-vs-tools width (persisted; `Blockly.svgResize` on change). Open tabs / collapsed / dock-width / split all persist in `localStorage`. **Busy-pin invariant:** a panel holding a live session (recording, hand-guide, or an active tutorial that owns the toolbox restriction) can't be closed/evicted — and each open panel is rendered as a stable-keyed `<section>` whose content comes from `tab.render()` (invoked, NOT `<tab.render/>`), so a dock re-render NEVER remounts a live JogPanel/RecordPanel (a spurious remount would re-torque the arm / cancel a recording). `WorkshopPage.js` restructured around it; `RunControls` Protokoll log is now collapsed-by-default (auto-opens on run/error); `Debug` folded into the dock (the old 3-column grid mode is gone). `CameraFeedOverlay` gained a `fill` prop (feed grows to the panel height, `object-contain`, with object-contain-aware click-mapping so click-to-mark stays pixel-accurate); `UrdfTwin` gained a `ResizeObserver` so the 3D view reflows on dock/panel drags. React-image rebuild required.
* **Leader-toggle readiness gate (`components/Workshop/LeaderToggle.jsx`): the blocking overlay now HOLDS past the POST until the arm is genuinely back.** `docker_manager.restart_open_manipulator` runs `up -d` (no `--wait`), so the POST returns when the container STARTS, not when the follower has re-homed (~15-20 s) + the camera reconnected — the old code cleared the overlay early, leaving a frozen camera + clickable controls on a not-ready arm. The gate (browser-observed; rosbridge stays up via `--no-deps`) holds until the scene camera delivers frames AGAIN + `/joint_states` flows AGAIN + the follower has **moved-then-settled** (a **motion-witnessed latch** — a settle only counts once the arm was seen moving, else after a 12 s floor for the already-at-HOME case — so it can't clear during the static pre-re-home window), past a 4 s min-settle, with a 90 s hard cap → manual „Trotzdem fortfahren". No GUI/`.exe` change.
* **Smooth trajectory REPLAY (`workflow/trajectory_builder.py` + `handlers/trajectory.py` + `physical_ai_server._trajectory_publisher` + `sim_arm.py`) — was laggy + jumped every ~1 s.** Root cause: `chunked_publish` paced every full chunk by a fixed `chunk_duration_s` (1.0 s) while a **25 Hz** recorded chunk of 30 points spans ~1.2 s, so each new `JointTrajectory` preempted the still-running one early → a forward jump; and position-only points → the JTC held at ~0 velocity at each chunk boundary (steppy). Fix = **(A)** pace each full chunk by its ACTUAL span (`chunk[-1][1]`, mirroring the remainder branch) — a **no-op for 30 Hz workflow/jog chunks (zero regression)** — plus **(C)** `resegment_trajectory(..., with_velocities=True)` attaches central-difference velocities (v=0 at start/stop, **provably ≤ the per-joint velocity floor** since the segment times already passed it), emitted as an optional 3rd tuple element `(q, t, v)` that `_trajectory_publisher` sets as `point.velocities` → the topic-published position-command JTC uses a **cubic spline with velocity continuity across chunk boundaries**. **The velocities are REPLAY-ONLY (`with_velocities` flag):** workflow moves / jog / grasp keep emitting 2-tuples → position-only, byte-identical; Aufnahme/teleop/inference are a different path entirely and untouched. Arbiter/stop semantics unchanged (`should_stop` still polled per-point + every ≤50 ms in `_pace`). New regression tests (fake-clock pace test that fails under the old fixed pace + velocity math/bound tests). Adversarially verified SHIP by an Opus-4.8 agent.

## Recent changes — Roboter Studio UFACTORY-parity: manual arm control + code-view + tempo + trajectory replay (2026-07-01, v2.11.0)

Phase 1 + 2a + 2b of the UFACTORY-parity build, shipped together after a 6-agent Opus-4.8 deep review + adversarial concurrency verification (final verdict SHIP). Durable invariants:

* **A follower can now be driven DIRECTLY from the Roboter Studio editor (jog / hand-guide / record / replay) — arbitrated so ONLY ONE writer ever touches `/leader/joint_trajectory`.** Four ROS services on the reentrant preempt group (`physical_ai_interfaces/srv/WorkshopJog|WorkshopHandGuide|WorkshopRecordControl|WorkshopReplay.srv` + the 2a `WorkshopCapturePose.srv` → **interfaces rebuild required**). `WorkshopJog` (joint/cartesian/drive_to) nudges via the SAME velocity-floored quintic path as a workflow move (refuses out-of-range, never silently clamps). `WorkshopHandGuide` torques the follower OFF for hand-teaching (limp, same mechanism as the touch-off) and is the universal manual-mode exit. `WorkshopRecordControl` (start/stop/cancel) samples the hand-guided follower at ~25 Hz into CONTRACT-B `points_json` (`{"fps":25,"points":[[j1..j5,grip,t_s],…]}`, 7 floats/pt), bounded by `RECORD_MAX_S=120`. `WorkshopReplay` re-segments recorded points through the velocity floor (a ×speed becomes "≤×speed, clamped where unsafe") with a floor-checked lead-in from the current pose. New Blockly block `edubotics_replay_trajectory` + `handlers/trajectory.py::replay_trajectory` run the same path in a program.
* **THE arbiter invariant (do not regress): `on_manual == (_manual_persistent or _manual_transient_ops > 0)`, mutated ONLY under `self._mode_lock`.** `on_manual` is DERIVED via `_recompute_on_manual_locked()` (the only writers are the ctor + that helper). Jog/replay are TRANSIENT (refcounted claim/release); hand-guide/record are PERSISTENT (a flag held until an explicit „Beenden"/cancel/cap-finish). Every mode entry (workflow/record/inference/the 4 manual services/capture) claims under `_mode_lock` around BOTH the `_assert_no_other_active` check AND the flag set; `_mode_lock` is ALWAYS released before `_manual_lock`/`_dxl_torque_lock` (lock order is `_manual_lock → _mode_lock` only, never the reverse → no deadlock). A hard-exit **generation** (`_manual_exit_gen`, bumped by „Beenden") is snapshotted at claim and re-checked after acquiring `_manual_lock` AND after the (blocking) re-torque, and folded into replay's `should_stop`, so the arm can NEVER drive after the student pressed stop. A torque-ON-fail retains the session (fail-loud, never drives a possibly-limp arm); a 30 s idle watchdog re-torques + resets an abandoned session (it re-checks activity freshness UNDER `_mode_lock`, so it can't clobber a live claim; a frontend keepalive keeps an actively-used hand-guide alive). The activity stamp is written INSIDE the claim lock for all four claim paths.
* **The collision e-stop is GATED OFF during manual mode (the one sanctioned Rule §2 scope change, user-approved).** `collision_monitor.py` gates the detector off when `on_manual` (same as `on_workflow`/`on_inference`) because follower-only Roboter Studio has NO leader and hand-guiding presses the arm at ~0 velocity (indistinguishable from a collision). F5 additions: a `COLLISION_SETTLE_WINDOW_S=0.5` re-armed on every re-torque (holding-current spike), and a **leader-gate** — a trip is DROPPED when `not leader_appears_active()` (no live `/leader/joint_states`), so a leader-less trip can never wedge a student with no recovery path. **`/leader/joint_states` delivery is now SAFETY-LOAD-BEARING for teleop/recording collision protection** (a future topic/QoS change would silently disable it; `test_press_trips_in_teleop_recording_mode` is the regression guard). `on_inference`/recording behaviour is otherwise byte-unchanged.
* **Replayed RECORDED points are floor-checked (not just the lead-in) — an untrusted `/workflow/start` payload can't drive the tool below the table.** `resegment_trajectory(point_floor_check=…)` refuses (German) any recorded waypoint below `z < fz - WORKSPACE_FLOOR_MARGIN_M`; a legitimate hand-guided recording is above-table by construction so it never false-refuses. `capture_pose` now shares jog/replay's stale-readback + `isfinite` guards (was able to save a frozen/NaN destination).
* **Tempo + code-view (2a).** A per-browser run-bar multiplier (0.5/1/2, rides a `tempo` sibling in `workflow_json`) + a per-move `GESCHWINDIGKEIT` field on the 5 transit blocks, applied in `motion._publish_motion` BEHIND the velocity-safe floor (a speed-up can never exceed the per-joint velocity floor — the floor is re-applied last with `max()`); server `_parse_tempo` clamps `[0.5,2.0]`, cloud `_validate_tempo` rejects out-of-range. **Code-view** renders the whole Blockly program as real English-API Python (`pythonCodeGen.js`, lazy chunk). „Position merken" (`capture_pose`) stores the FK end-effector pose (Z verbatim, works without calibration).
* **Cloud persists trajectories in the SAME store as workflows (migration `034_workflow_trajectories.sql`).** A `workflow_trajectories` child table (RLS cloned from the versions template with `(SELECT auth.uid())` InitPlan form, **NOT in the realtime publication**, SQL-enforced prune cap 16, FK+CASCADE to workflows+users). 5 IDOR-gated routes (`_assert_workflow_owned`/`_assert_workflow_visible`) + a `by-name` lookup + clone carry-forward, all keyed to the JWT user (never a body field). `validate_trajectory` enforces the 7-float/pt contract, finite (rejects NaN/Inf), ≤5000 pts, ≤256 KB, `0<fps≤1000`; **trajectory names mirror the backend `_DESTINATION_NAME_RE` (1–40 chars + `[A-Za-zÄÖÜäöüß0-9 _-]`)** across backend/frontend/cloud. `POST /workflows/*` is now **per-user rate-keyed** (was IP-keyed → NAT-classroom 429s). Migration applies at golden-order W1 BEFORE the cloud-API deploy (schema-probe gates it). This is a save/version/share store only — the arm control + replay execution stay 100% local (ROS/Docker); the browser just fetches a saved trajectory by name at run time and hands it to the local runtime.
* **Ships:** physical-ai-server (interfaces rebuild + workflow/motion/collision) + manager (React) image rebuilds; migration 034 (W1). No new `EDUBOTICS_*` env, no Modal change. Gates green: server 560/4, cloud 208, frontend 184/26, robotis 379, enum-parity + interfaces 40==40. Rig-validation-pending (physical, not code): jog cadence/torque latency, drive_to jaw convention, replay floor-refusal margin at the table, leader-gate on a real collision.

## Recent changes — Roboter Studio 3-step calibration + dataset-edit/camera fixes (2026-06-22, v2.9.4)

Three independent ship-ready fixes, bundled into one release:

* **Roboter Studio calibration dropped from 4 steps to 3 — the colour-profile ("Farbprofil") step is GONE; the editor unlocks after the touch-off.** The `calibrated` gate in `WorkshopPage.js` no longer reads `hasColorProfile`, and `CalibrationWizard.jsx`'s `STEPS` drops the `color_profile` entry. The grasp/projection runtime needs ONLY intrinsics + extrinsic + the touch-off `z_table` (all from steps 1–3); the colour profile gated nothing else — `_build_perception` builds fine with an empty profile and there is NO backend workflow-start gate on it. **Consequence (intended):** colour-detection blocks (`detect_color`/`count_color`/`wait_until_color`/colour-narrowed `detect_object`) now fail loud (*„Farbe … nicht kalibriert"*) since the profile YAML is never created; object (YOLOX) + marker (AprilTag) detection are unaffected. The two colour tutorials (`roten_wuerfel_aufnehmen`, `zaehle_blaue_objekte`) were removed from `tutorialIndex.js` + deleted; `ColorProfileStep.jsx` deleted. The backend `color_profile.py` / `/calibration` capture-colour service are LEFT in place but unreferenced (re-adding the wizard step would re-enable colour detection with no backend change). React-image rebuild required. **(Superseded by P4, 2026-06-28: `color_profile.py`, `coco_classes.py`, the capture-colour service + `CalibrationCaptureColor.srv`, the colour/COCO/marker/open-vocab detection blocks, and the whole YOLOX/cloud-vision backend were DELETED — AprilTag named-object detection is the only perception path now, so re-adding the wizard step would NOT re-enable colour detection.)**
* **Dataset-edit: a v3.0 dataset with a corrupt/truncated `info.json` no longer routes to the DESTRUCTIVE legacy v2.1 editor.** Routing now keys on POSITIVE v2.x detection (`data_editor_v3.is_v21_dataset`) instead of `not is_v3_dataset`: the legacy in-place editor runs ONLY when `meta/info.json` positively declares a v2.x `codebase_version`. A v3.0 / missing / unreadable-info dataset routes to the v3 module, which fails loud in German (*„… beschädigt"*) and leaves the tree byte-untouched. Fixes the silent batch-path no-op that clobbered `info.json` to `{}` and falsely reported success. Symmetric across DELETE + MERGE (all-corrupt merge is refused, not silently legacy-merged). 41 deps-free tests green (`test_data_editor_v3_gate.py` 20 + `test_dataset_edit_subprocess.py` 21). physical-ai-server image rebuild required.
* **Scene camera feed in Roboter Studio was black — `web_video_server`'s `compressed` transport auto-appends `/compressed`.** Passing the already-`/compressed`-suffixed topic subscribed to the phantom `…/compressed/compressed` (no publisher). `CameraFeedOverlay.jsx` now strips one `/compressed` for the stream URL only; the rosbridge liveness subscription keeps the real topic. React-image rebuild required.

## Recent changes — Roboter Studio modernization, partial ship (2026-06-19, v2.9.3)

Of the six benchmarked modernization fixes (Opus deep-review of calibration/perception/IK/workflow vs 2025-26 SOTA), **only #1 and #6 shipped in v2.9.3** — the two pure-correctness, no-rig-risk fixes. (v2.9.2 carried the identical #1+#6 code but its image build failed on an UNRELATED transitive-dep break — `scipy 1.18.0` dropped numpy-1.x support and uses `np.long` against the forced `numpy==1.26.4` cv_bridge floor; fixed by capping `scipy>=1.14.0,<1.18` in all three server Dockerfiles. Never widen that cap back to `<2.0.0` while numpy is floored at 1.26.4.) **#2 (trajectory velocities/accelerations), #3 (extrinsic ground-truth verify), #4 (DEIMv2/D-FINE detector path), and #5 (oriented top-down grasp) were deliberately HELD on branch `roboter-studio-modernization` (WIP commit, unpushed)** pending rig validation — #5 in particular can REGRESS grasp on elongated objects until `EDUBOTICS_GRASP_ROLL_DEG`'s jaw-convention (EE-y vs EE-z, 90° apart) is verified on the real rig. **Image rebuild required** (server calibration/motion + compose); 210 server tests green. Durable invariants of what shipped:

* **#1 — per-rig intrinsic calibration is MANDATORY; factory-default seeding DELETED (never re-add it).** `calibration_manager._seed_factory_intrinsics` and the `EDUBOTICS_FACTORY_*` env block are GONE — a guessed focal length (the old `fx=600` vs the Innomaker's ~102° lens) scales every projected XY, and the touch-off only fixes grasp HEIGHT, not lateral scale. `_load_persisted_intrinsics` AND the runtime `physical_ai_server._load_workflow_calibration` now SKIP any YAML whose `source == factory_default` (so an upgraded rig with a stale seeded file still must calibrate). The extrinsic step already gates on `has_intrinsics`, so this is enforced end-to-end. Motion's `_resolve_target` now distinguishes "camera not calibrated" (intrinsics/extrinsics/board_z missing) from "touch-off missing" (z_table) in its German error. React `IntrinsicCalibStep` carries a "Dieser Schritt ist erforderlich" note. **Classroom impact: a rig that relied on the factory default (or has a stale `source=factory_default` YAML) now REFUSES perception grasping until the student completes the 12-frame ChArUco intrinsic step.**
* **#6 — interpreter math fails loud (was silent wrong-values).** `math_arithmetic DIVIDE` by zero and `math_modulo` by zero raised `0.0` silently; now they raise a German `InterpreterError`. The `math_modulo` `or 1` idiom (which turned an explicit `0` divisor into `1`) is fixed to a real None-check. `POWER` with a negative base + fractional exponent (a Python `complex`) is also rejected. Aligns the value layer with the motion layer's "no silent fallbacks".

## Recent changes — Roboter Studio redesign (2026-06-18, branch `roboter-studio-redesign`, NOT yet shipped)

**Roboter Studio (Blockly + classical CV, layer 9) was rebuilt end-to-end for reliability with no silent fallbacks**, for a German classroom whose Roboter-Studio kit is ONE OMX **follower** + ONE **scene camera** (no leader, no gripper/eye-in-hand cam in this mode). Throwaway spec: `docs/plans/2026-06-18-roboter-studio-redesign.md` (+ `2026-06-18-review-fixes-handoff.md`). The durable invariants:

* **Follower-only Roboter Studio — the teleop arbiter/bridge is DELETED, never re-add it.** The 2026-06-17 leader-contention fight (SetBool → bridge → `switch_controller`) is gone: the leader is simply **never launched** in this mode (`EDUBOTICS_FOLLOWER_ONLY=1`, already supported by `entrypoint_omx.sh`), so the workflow trajectory publisher is the sole writer on `/leader/joint_trajectory` — no contention, no arbiter, no bridge. **`controller_manager_msgs` stays OUT of the physical_ai_server image** (it crashes the node — Fast-CDR 2.x ABI mismatch vs the image's pinned Fast-CDR; see MEMORY `ws1-controller-manager-msgs-abi-crash`). The student starts a NORMAL both-arms session, then flips into Roboter Studio from the **React tab** via a `LeaderToggle` → a **GUI localhost HTTP bridge** (`gui/app/roboter_studio_control.py`, port **8769**, 127.0.0.1-bound, Origin-checked) → `docker_manager.restart_open_manipulator` regenerates the `.env` (`generate_env_file(follower_only=…)`, MANAGED `EDUBOTICS_FOLLOWER_ONLY` key) and recreates **only** `open_manipulator` (`compose up -d --force-recreate --no-deps`). `physical_ai_server` + `physical_ai_manager` stay up; the follower re-homes via a deterministic startup quintic to `motion.HOME_JOINTS_RAD`. The toggle self-hides on Jetson/cloud (no bridge). **Cross-mode guard:** the toggle is disabled during RECORDING/INFERENCING/INFERENCE_LOADING (restarting the arm container mid-record corrupts the episode).
* **Closed-form analytical IK only — pure NumPy, no PyKDL/TRAC-IK/IKFast.** `workflow/ik_solver.py` is an exact NumPy FK + closed-form strict-vertical (top-down) 5-DOF IK for the OMX-F (bent upper link `θ0=20.14°`, deterministic elbow-up). No numerical-IK fallback: an unreachable target returns `None` → the motion handler raises a clean German "Arbeitsbereich" error. The strict-vertical reach is a table-top **annulus** (~0.10–0.28 m radius). FK∘IK round-trip is a pure-Python CI gate (`test_ik_solver.py`, no container). The solver is built ONCE per server lifetime (shared by the workflow + FK/touch-off paths). The old `solve_quat` orientation arg is position-only now (auto-pose is gone).
* **Calibration = L-jig + ChArUco single-shot extrinsic + touch-off table height + per-rig intrinsics** (`workflow/calibration_manager.py`). (1) **Per-rig ChArUco intrinsic calibration (12-frame) is MANDATORY** — the factory-default seeding was removed 2026-06-19 / v2.9.3 (see the modernization section above; `EDUBOTICS_FACTORY_*` no longer exist, a `source=factory_default` YAML is ignored). (2) Single-shot scene extrinsic: board seated against a 3D-printed L-jig at a known offset → ChArUco `matchImagePoints` → default `cv2.solvePnP` (iterative; NOT `SOLVEPNP_IPPE_SQUARE` — IPPE_SQUARE is for a single 4-point marker, whereas the solve runs over all matched ChArUco corners) → compose with the jig-known `T_board_to_base` (yaw from `EDUBOTICS_BOARD_YAW_DEG`); hard reprojection/corner gates. (3) **Touch-off ("Tisch vermessen")**: torque-off the follower (`_set_follower_torque`), student hand-guides the tip to tap the table ≥3 spread points → `ik.fk()` → least-squares plane (`z_table` + tilt); gates reject near-collinear/high-residual captures (`TABLE_TOUCH_MIN_MINOR_M` minor-axis SVD). **DUAL Z-KEY CONVENTION (don't conflate):** `board_table_z` = the supplied/board-area surface height (written by the extrinsic solve); **`z_table` = the MEASURED end-effector-frame grasp height, written ONLY by the touch-off**. A loose `TABLE_TOUCH_VS_CAMERA_MAX_M=0.12 m` cross-check guards gross mis-placement. **A missing touch-off → `z_table` absent → `mark_destination`/grasp correctly REFUSE** with a German "Tisch vermessen zuerst" error (the `z_table=0.0` fallback was removed — never reintroduce it).
* **Generic object-agnostic grasp + fail-loud detection** (`workflow/handlers/motion.py` + `perception_blocks.py`). Grasp = centroid → table projection → strict-vertical descend to `z_table + EDUBOTICS_GRASP_CLEARANCE_M` (default 0.012); fixed `EDUBOTICS_GRASP_ROLL_DEG`; a **workspace floor** (`WORKSPACE_FLOOR_MARGIN_M`) refuses any target below the table plane ("Tischebene"). All three detectors (color/YOLOX-COCO/AprilTag) + open-vocab are first-class and **fail loud at the detect block on first run** (NOT a workflow-START preflight; `_require_*` guards), so the error names the block and catches a backend dropping mid-run; the old silent-`[]` is gone. A **frame-freshness gate** (`_SCENE_FRAME_MAX_AGE_S = 1.0 s` via `get_scene_frame_age`) refuses detection on a frozen camera. Motion-handler tests: `test/test_motion_handlers.py` (real IKSolver + stub ctx).
* **WS3 — `destination_ref` value block.** A new value-output Blockly block emits a pinned destination name into `move_to`/`drop_at` (runtime resolves via `motion._resolve_target`'s string path). `destination_pin` stays the statement that registers the point. React `blocks/destinations.js` + `handlers/destinations.destination_ref`.
* **Dead-code deletions (T1):** `workflow/auto_pose.py` + its 2 tests; `physical_ai_server.py::calibration_auto_pose_callback` + `calibration_execute_pose_callback` + their `/calibration/auto_pose` + `/calibration/execute_pose` service registrations + the `AutoPoseSuggest`/`ExecuteCalibrationPose` srv imports; the React `autoPoseSuggest`/`executeCalibrationPose` hooks. The `.srv` files + their CMakeLists lines are LEFT in place (unregistered only). `project_base_to_pixel` and `_BroadcastShim` are KEPT (both still live/tested).
* **Rule §2 (the recording/teleop collision e-stop) is UNTOUCHED.** That guard uses BOTH arms and is recording-only; follower-only is Roboter-Studio-only. The collision monitor / `force_resume_teleop` / HOME_FOLLOWER↔RESUME_TELEOP↔FORCE_RESUME state machine stay byte-equivalent. Rule §3 (physical-ai-server COPY-wholesale) holds — every workflow file stays a package source file, never an overlay. **Image rebuild required** (multi-layer: React wizard + blocks + tutorials, server IK/calibration/perception/workflow + deletions, open_manipulator follower-only startup home); hot-deploys are ephemeral until `build-images.sh`/`docker-publish.yml` ships it.

## Recent changes — GHCR image delivery + offline install REMOVED (2026-06-11, v2.8.2)

**Students now pull images from GitHub Container Registry, not Docker Hub.** This supersedes the Docker-Hub/`nettername`-only world and the entire offline two-file-launcher path described in older sections below — read this first; treat the older "OFFLINE installer" / `bundled_digests.json` / `nettername`-only invariants as HISTORICAL.

* **Registry: GHCR primary (`ghcr.io/svendanilborodun/*`) + Docker Hub fallback (`nettername/*`).** Escapes Docker Hub's anonymous 100-pulls/6h-per-IP limit that 429'd 30-PC classrooms. The two registries are **dual-pushed** (CI `docker-publish.yml::retag` mirrors every tag Hub→GHCR via `imagetools create`; content/digest-identical). Every runtime surface defaults to GHCR with a Hub fallback: `gui/app/constants.py` (`REGISTRY`/`REGISTRY_FALLBACK`/`IMAGE_TAG` resolved env→`docker/versions.env`→default), `docker-compose.yml`+`docker-compose.jetson.yml` (`${REGISTRY:-ghcr.io/svendanilborodun}`), `pull_images.ps1`/`verify_system.ps1`, `jetson_agent/{agent.py,setup.sh,docker-compose.jetson.yml}`, `.env.template`. CI emits `REGISTRY=ghcr.io/svendanilborodun` + `REGISTRY_FALLBACK=nettername` into `versions.env`. **Rollback (no rebuild):** `EDUBOTICS_REGISTRY=nettername`.
* **Runtime fallback (GUI + installer + Jetson):** pull GHCR; on failure pull the digest-identical Hub twin and `docker tag` it to the GHCR name so compose's single `${REGISTRY}` ref resolves. The GUI/Jetson retry GHCR (2–3×) before falling back; `pull_images.ps1` retries GHCR 3× before Hub (a transient GHCR 502 must not stampede a classroom onto rate-limited Hub). The `bundled_digests.json` sidecar is **DELETED** (a real `docker pull` always yields a RepoDigest, so it was inert online).
* **Offline install is GONE.** Deleted: `installer/stub/*` (the mingw launcher + `.dat` packer), `installer/scripts/load_images.ps1`, `stage_bundle.ps1`, the `release.yml` W5b R2-bundle job, `bundle-test.yml`, the `ci.yml` `bundle-stub-roundtrip` job, `tests/test_bundle_digest_gate.py`, the R2 secrets. `.iss` Step 3b removed; Step 5 + `finalize_install.ps1` call `pull_images.ps1` directly. Installs are ONLINE-only.
* **Pipeline reliability (the cleanest-pipeline pass):** `docker-publish.yml::build` routes `docker.io` through `mirror.gcr.io` (buildkit `registry-mirrors`) so the build's official bases (`node`, `nginx`) never hit Docker Hub's limit (`robotis/*` fall back to docker.io). The retag's Hub-side is **best-effort** (GHCR is primary/fatal; a Hub 429 warns, doesn't fail the release). The semver `:X.Y.Z` tag **always re-points on both registries** (NOT existence-gated) so a failed-then-retried release reconciles both registries to the final build. `smoke-test` exercises the **GHCR** images (the student primary), not the Hub copies. The standalone `tags:` trigger on `docker-publish.yml` was REMOVED (no more dual-fire; a tag fires only `release.yml` W4). `packages: write` on `docker-publish.yml::retag` + `release.yml::docker` (zizmor superset). Plan: `docs/plans/2026-06-11-ghcr-image-delivery-plan.md`.

## Recent changes — OFFLINE installer pilot bugfix: two bugs broke the first real Windows install (2026-06-09)

The first real Windows-rig pilot of the two-file offline launcher **fell back to an ONLINE Docker Hub pull** (offline promise broken). Root-caused live to **two independent bugs**, both fixed + live-validated on the rig. **Committed locally, NOT pushed/tagged — the installer students download stays broken until a new release.**

* **PowerShell `EAP=Stop` + native stderr = terminating `NativeCommandError` (PS 5.1).** A native `wsl`/`docker` command that writes to stderr is promoted to a TERMINATING error under file-level `$ErrorActionPreference='Stop'` — for EVERY redirection form (`2>&1`, `2>$null`, `*>$null 2>&1`), and **even on success** (`docker info` prints `WARNING: No swap limit support` to stderr on a healthy daemon; `docker image inspect <missing>` prints `No such image`). `import_edubotics_wsl.ps1`'s dockerd-readiness poll threw on iteration 1 → exit 1 in ~10 s → Inno treated Step 4 as failed. Hit **4 scripts** (`import_edubotics_wsl.ps1`, `load_images.ps1`, `pull_images.ps1`, `install_prerequisites.ps1`) — between them every install path (online/offline/fresh/upgrade/finalize). Fix: flip each to `$ErrorActionPreference='Continue'` (the proven-immune `verify_system.ps1` pattern) + decide success via `$LASTEXITCODE`. `import_edubotics_wsl.ps1`'s dockerd poll also now captures stderr to a temp file (no `2>&1` noise) with a guarded recheck loop after the manual `start-dockerd.sh`.
* **Inno `IsDistroRegistered()` mis-parsed UTF-16 → silently skipped the offline load.** `wsl --list --quiet` emits BOM-less UTF-16LE; Inno's `LoadStringsFromFile` reads it as ANSI (a NUL between every byte) so `Line='EduBotics'` never matched → returned False **even when the distro WAS registered** → `ShouldPullImages` False → **Step 5 `load_images.ps1` skipped entirely** (no `[Run]` entry). Independent of the EAP bug (would skip Step 5 even with it fixed); only fatal for `ShouldPullImages` — the `ShouldImportDistro`/upgrade path is masked because `import_edubotics_wsl.ps1` re-checks with its own NUL-strip (volumes still preserved). Fix in `robotis_ai_setup.iss`: `LoadStringFromFile` raw bytes → `StringChangeEx` strip NUL+CR → whole-line `Pos` match (every other consumer in the repo already NUL-strips — `import_edubotics_wsl.ps1:92`, `load_images.ps1`, `verify_system.ps1`, `gui/app/docker_manager.py:101`; the Pascal function was the lone exception). `GetDistroRootfsVersion` is fine — `wsl -- cat` returns plain ASCII, not UTF-16. (`LoadStringsFromFileInCP` would also work but needs Inno 6.3+; the NUL-strip is version-independent.)
* **Regression guard + validation.** New `ci.yml` job `powershell-native-stderr` (`.github/scripts/ps_native_stderr_lint.py`, Linux static lint) fails any `.ps1` pairing file-level EAP=Stop with a native wsl/docker call that captures stderr; self-tested by `tests/test_ps_native_stderr_lint.py`. Bug B was validated with a throwaway test `.iss` against the real registered distro (old=FALSE / new=TRUE); the full offline path was validated live on the rig (import exit 0, all 3 images `docker load`ed offline, sidecar seeded, ProgramData tarballs consumed, **zero Hub traffic**).
* **Auto-update-after-offline-install hardened + re-validated (2026-06-10).** The sidecar gate (`docker_manager._resolve_local_digest`) used to fall back to the install-seeded `bundled_digests.json` digest whenever the local RepoDigest was empty — but an EMPTY RepoDigest means EITHER a `docker load`-ed bundle image (moby#22011) OR the image is **absent**. A stale sidecar for a DELETED image (e.g. the distro was re-created while the install-dir sidecar survived) was therefore reported "current", silently skipping the pull it needed → `manifest unknown` at compose up. Fix: new `_image_present_locally()` (a `docker image inspect {{.Id}}` rc check) gates the sidecar fallback on the image actually being present; only called when the RepoDigest is empty, so a normal pulled image pays nothing. Tests in `tests/test_bundle_digest_gate.py` (now 26). Re-validated LIVE against this rig's pilot install (3 images loaded with empty RepoDigests + the `:latest` sidecar): every auto-update branch correct — online+unchanged → skip (sidecar list-digests **==** live Docker Hub `:latest`, no spurious 12.3 GB re-pull), online+new → pull, offline → use loaded, absent+stale-sidecar → pull.
* **Full offline bundle BUILT + PROVEN locally on the rig (2026-06-10) — no CI/Windows-C-toolchain needed.** The "no C compiler on Windows" blocker is solved by cross-compiling the launcher in the **WSL `Ubuntu-24.04` distro** (`apt-get install gcc-mingw-w64-x86-64` → `x86_64-w64-mingw32-windres` + `x86_64-w64-mingw32-gcc`, byte-identical flags to `bundle-test.yml`); a successful local build implies the CI build. Reproduced the whole `bundle-test.yml` flow on the rig (scripts in `C:\Users\svend\cloud\edb_bundle_build\`): ISCC-compiled inner `EduBotics_Setup.exe` + `docker save | gzip -1` the 3 EduBotics-distro images (1.5 G+2.9 G+26 M = 4.4 G) + the install sidecar → `pack_payload.py pack` → **`EduBotics_Setup_Full.exe` (243 K, PE32+ x86-64) + `.dat` (4.56 G, 8 members)**. Proven: (a) the launcher's REAL C extraction core (`edb_extract_cli.exe` cross-built from `edb_payload.c`) extracts the 4.56 G `.dat` on Windows in 18 s, all 3 tarballs SHA256-verified; (b) the FIXED `stage_bundle.ps1`+`load_images.ps1` do a true offline load — removed all 3 images then reloaded 3/3 via `docker load`, sha gate, sidecar seeded, `EXIT=0`, **zero Hub** (Bug A fix confirmed on real docker). ONLY remaining for full end-to-end = a human double-clicking `EduBotics_Setup_Full.exe` on a clean PC (the launcher GUI shell + Inno wizard + UAC + SmartScreen/Smart-App-Control on the unsigned `.exe` — the P4 unknowns).

## Recent changes — cloud-training cancel + live-progress fixes (2026-06-09)

Two production bugs in the cloud-training path, both fixed:

* **Live training progress was dead — an RLS recursion silently broke Supabase Realtime.** Migration 024's consolidated `users` "Users read consolidated" SELECT policy is INFINITELY RECURSIVE: its admin clause `EXISTS (SELECT 1 FROM users u2 …)` self-references `users`, and clause 2 reads `classrooms`, whose policy reads `users` back (mutual). The cloud API never hit it because every query runs as the **service-role key, which bypasses RLS (Rule §4)** — but Supabase **Realtime** evaluates the subscriber's RLS via `realtime.apply_rls()`/`list_changes()`, so every `trainings` change raised `42P17 infinite recursion detected in policy for relation "users"` and delivered ZERO `postgres_changes` events. The Modal worker wrote `current_step`/`loss_history` to the row fine; the browser never saw it (the channel still reported SUBSCRIBED, so `useSupabaseTrainings`'s 30 s poll fallback — which only runs when NOT subscribed — never engaged → frozen step counter / loss chart). **Lesson: Realtime is the canary for RLS recursion; the service-role API hides it, and the Supabase advisor linter does NOT catch it (it's a runtime error).** Fix = **migration 031** (`20260609140000_031_fix_rls_recursion.sql`): cross/self-table reads moved into SECURITY DEFINER helpers (`rls_is_admin` / `rls_user_classroom_id` / `rls_teacher_classroom_ids`) that bypass RLS so the predicate no longer recurses; authorization semantics byte-identical to 024. Affected every realtime-published table whose policy transitively reads `users`/`classrooms` (trainings, datasets, workflows, …). The 2026-05-27 `supabaseClient.js` `realtime.setAuth` fix was necessary but NOT sufficient — the recursion still killed delivery. Applied to prod 2026-06-09 via MCP (idempotent body; CI `supabase db push` re-applies as a no-op).
* **Cancel didn't stop the GPU ("just continues on Modal").** `modal_client.cancel_training_job` did `modal.FunctionCall.from_id(id).cancel.aio(terminate_containers=True)`, which RAISED at runtime under uvicorn on every attempt — rows wedged at `cancel_attempts=5 → failed` (credit freed) while the L4 kept billing to its `timeout_hours` cap. The usage is API-correct on modal 1.4.3 (the 1.1.2 `from_id`-handle cancel bug was fixed in 1.1.3); it's the `.aio()`-on-a-`from_id`-handle path bridging through Modal's synchronicity loop from inside the FastAPI loop that's fragile. `get_job_status` shared the pattern and failed SILENTLY → `UNKNOWN` (Modal status reconciliation was dead too). Fix: both now run Modal's **blocking API in `asyncio.to_thread`** (off the event loop, no `.aio()` bridging) and cancel logs the exception TYPE (`%r`). Defense-in-depth: the Modal worker (`training_handler.py`) now **self-terminates when its scoped `update_training_progress` RPC returns P0001** (row gone terminal / worker_token nulled), killing the training subprocess so the GPU is released even if the API cancel ever fails again — bounding the waste to one progress interval instead of the timeout cap. The worker's only in-band cancel signal IS that P0001 (it has no SELECT on the row — anon key + scoped RPC only). Tests: `cloud_training_api/app/tests/test_modal_client.py`, `tests/test_training_handler_cli.py::TestTerminalCancelDetection`. **Deploy note:** the worker change needs a MANUAL `modal deploy modal_app.py` (Rule §6) to take effect for new trainings; the cloud-api change ships via `railway-deploy-cloud-api.yml`.

## Recent changes — two-file offline launcher (>4 GB fix) + amd64 CUDA-slim (2026-06-09)

The 2026-06-08 one-file `EduBotics_Setup_Full.exe` (a 7-Zip SFX of stub + appended images) was UNSHIPPABLE: **Windows refuses to LAUNCH any single `.exe` larger than ~4 GiB** — the PE image-size field is a 32-bit ULONG (confirmed by Microsoft, Flexera, and 7-Zip's Igor Pavlov; **architecture-independent**, so a 64-bit SFX does NOT lift it). The ~19 GB bundle failed to open („this type can't be opened here"). Two changes fix it; the durable invariants:

* **Two-file launcher replaces the one-file SFX.** New students download TWO files into one folder — a tiny (~280 KB) mingw-w64-cross-compiled launcher `EduBotics_Setup_Full.exe` + a companion `EduBotics_Setup_Full.dat` (an **„EDBP1"** container holding the inner `EduBotics_Setup.exe` + `images/<repo>.tar.gz(.sha256)` + `bundled_digests.json`) — and double-click the `.exe`. It free-space-prechecks, extracts to `%LOCALAPPDATA%\EduBotics\stage-<id>` (German progress window + Cancel + single-instance mutex), then runs the inner installer FROM that dir so Inno's `{src}` resolves there — so **`stage_bundle.ps1` / `load_images.ps1` / the `.iss` are byte-UNCHANGED**. The launched PE stays <4 GiB (always loadable); the `.dat` is read with 64-bit I/O (sequential, path-traversal-safe). Source is **in-repo** `robotis_ai_setup/installer/stub/` (`main.c` Win32 launcher + portable `edb_payload.c/.h` reader + `pack_payload.py` writer + `launcher.rc`/`launcher.manifest` = asInvoker + VERSIONINFO + `edb_extract_cli.c`). The vendored `installer/sfx/` (7zSD.sfx) is **DELETED**. The launcher cross-builds on the Linux runner in `release.yml::bundle` + `bundle-test.yml` (mingw-w64 apt + `windres`); `ci.yml::bundle-stub-roundtrip` packs+extracts a synthetic **>4 GiB** payload every PR (the only way to prove the 64-bit framing without a Windows rig).
* **amd64 student image CUDA-slimmed (~16 GB → ~5-6 GB).** ~13 GB of CUDA (torch+cu128 + `/usr/local/cuda`) is in IMMUTABLE base layers, so an overlay rm only writes whiteouts `docker save` still ships. A build-arg-gated `SLIM_CUDA` step in `physical_ai_server/Dockerfile` (passed `=1` ONLY for amd64 by `build-images.sh`; **arm64/Jetson default `0` → no-op, KEEPS GPU torch**) swaps torch+cu128 → **torch 2.7.0+cpu** (still satisfies LeRobot 0.5.1's `torch>=2.7,<2.11` — Rule §5 unchanged), drops `nvidia-*`/`triton`/`torchaudio` + `/usr/local/cuda`, placed BEFORE the cross-arch numpy<2 floor pin and the build-time smoke gates (which then validate CPU torch). `build-images.sh::flatten_amd64_image` (amd64-only, between `--load` and the push loop) collapses the whiteouts via STREAMED `docker export | docker import` (`--platform linux/amd64`-pinned), re-applies + verifies the runtime config, and runs a post-flatten node-import smoke. CI ceiling: `docker-publish.yml::smoke-test` asserts the amd64 `.Size` < 11 GB (calibrate down after a real build → record in `docs/plans/2026-06-09-amd64-cuda-slim.md`). CPU-only is SAFE: no unguarded `.cuda()` on the student path; `inference_manager.load_policy()` returns a German „needs GPU" error when CUDA is absent; recording never loads a policy; on-device training is Cloud-only.
* **The sidecar invariant — DON'T REGRESS (UNCHANGED):** a `docker load`-ed image has EMPTY `RepoDigests` (moby#22011) and a later `docker pull`/`compose pull` re-downloads every layer (moby#46664). The install-seeded **`bundled_digests.json` sidecar** (manifest-LIST digest per image, written by `load_images.ps1`, read via `constants.BUNDLED_DIGESTS_FILE`) + the sidecar-aware `docker_manager._image_is_current()` gate **MUST cover BOTH `check_for_updates()` (launch) AND `_compose_pull()` (env-start)**. The SAME FLATTENED image is both pushed AND bundle-saved, and `retag` shares its manifest across `:latest`/`:X.Y.Z`, so the gate stays consistent after the slim: no spurious re-pull, a genuine version bump still pulls. **Update-bandwidth trade-off:** flattening to ~one layer means an online auto-update re-pulls the full ~5-6 GB layer (no base delta) — accepted (image ~3× smaller; updates ~once/release; the offline bundle covers new installs). `_compose_pull` timeout raised 600→1800 s for the single big layer. Tests: `tests/test_bundle_digest_gate.py`. Do NOT blanket-set `EDUBOTICS_SKIP_AUTO_PULL`.
* **Installer (`installer/scripts/`, logic UNCHANGED):** `load_images.ps1` is the Step-5 dispatcher — *bundle present → sha256-verify → stdin `docker load` → idempotent/partial-safe → seed sidecar → cleanup; absent → `pull_images.ps1`* — with a stale-bundle tag-mismatch guard. `stage_bundle.ps1` (Step 3b, ungated) relocates the bundle from the launcher's `%LOCALAPPDATA%` extract dir to `%ProgramData%\EduBotics\bundle` BEFORE any reboot/UAC teardown (fresh-WSL2 fix). The `.iss` adds Step 3b + Step 5 `load_images.ps1 -BundleDir`.
* **CI / R2:** the tag-gated, job-level `continue-on-error` `bundle` LEAF in `release.yml` (W5b) builds the launcher + packs the `.dat` (per-image `docker save | gzip` + digest sidecar) → R2 multipart (`AWS_DEFAULT_REGION=auto` + `AWS_REQUEST_CHECKSUM_CALCULATION=when_required` — aws-cli's default CRC is rejected by R2 — + `head-object` verify of all 4 objects). Preflight skips green until the R2 secrets are set (the launcher source is in-repo, no vendoring). R2 secrets (live): `R2_ACCOUNT_ID/ACCESS_KEY_ID/SECRET_ACCESS_KEY/BUCKET/PUBLIC_BASE_URL`; bucket `edubotics-downloads`, public URL `https://pub-3fe9fc89aa054d68a15ad9fdff90426f.r2.dev`. Throwaway plans: `docs/plans/2026-06-08-offline-image-bundle.md` + `docs/plans/2026-06-09-amd64-cuda-slim.md`.
* **P4-UNPROVEN until a real Windows-rig pilot:** the launcher runtime (extract + `{src}` = extract-dir at real ~5-6 GB + German progress + free-space precheck), the reboot-required offline path, and **SmartScreen / Smart App Control** on the unsigned launcher (if the classroom image enables SAC, an unsigned launcher is HARD-blocked → code-signing graduates from deferred to REQUIRED; check for SAC in the pilot). Bundle integrity = HTTPS transport + the per-tarball SHA256 in `load_images.ps1` (**corruption-only, NOT tamper-resistance**). The `bundle` job is tag-only.

## Recent changes — camera preview fix + dataset-visibility / HF-identity overhaul (2026-06-08)

Four production bugs found on a student's Windows PC, fixed across GUI + React + cloud API + Supabase. All test suites green (GUI 212, cloud 81, React 74; eslint + vite build clean).

* **GUI camera preview was a SILENT no-op on the shipped `.exe` (Python 3.11 → Tk 8.6).** The role-assignment live preview (leLab PR-4) fed a binary P6 PPM to `tk.PhotoImage(data=...)`; Tk 8.6's image `-data` path is not NUL-safe, so every frame silently failed to decode — while recording (which JPEG-encodes via cv2, never touching Tk) worked fine. The build ships **Python 3.11/Tk 8.6** (`release-installer.yml`), NOT the 3.14/Tk 9.0 the `gui/requirements.txt` comment aspires to. Fix: `gui_app.py::_frame_to_photo_data` encodes each 2× subsampled BGR frame to **base64-PNG via `cv2.imencode`** (binary-safe on Tk 8.6 AND 9.0, no Pillow). The preview was also undiagnosable — every failure path was silent; now open failures, frameless cameras (~3 s timeout), and render errors each log ONCE to the Protokoll + show a German label, and a contention guard skips previews while the environment runs (`self.running`/`self.camera_bridge`). Tests: `robotis_ai_setup/tests/test_camera_preview_render.py`.

* **Students couldn't see their HF datasets in Training — root cause: a student's HF identity was never linked to their cloud account, and registration was a fragile silent client event.** Migration **030** adds `users.hf_username` — the SOLE per-student anchor for dataset discovery. The old `dataset_sweep` GUESSED authors from `trainings.dataset_name`/`datasets` rows and back-filled EVERY candidate user → it mass-imported ~200 upstream `RobotisSW`/`Hotteok` example datasets across every account (628 junk rows) AND poisoned each student's `register_dataset_safe` author anchor so real uploads 403'd. The sweep is **rewritten** (`services/dataset_sweep.py`): per-user `hf_username` ONLY (no guessing, no fan-out), an upstream-author **deny-list** (`services/hf_identity.py` — robotissw/hotteok/lerobot/huggingface/hf-internal-testing), and a **`DATASET_SWEEP_ENABLED` kill-switch**. New reliable registration paths: **`POST /datasets/sync`** (enumerates the caller's OWN HF namespace via `register_dataset_safe`, IDOR-safe — self-only) and **`PATCH /me {hf_username}`** (self-only setter). `GET /me` + `get_user_profile` now surface `hf_username`; the boot schema probe (`main.py`) gates the deploy on the column. The React app auto-links `hf_username` from the ROS whoami Benutzer-ID (`hooks/useMeProfile.js`). Cloud tests: `test_hf_identity.py`, `test_dataset_identity_routes.py`, rewritten sweep tests in `test_workgroups.py`.

* **Training-tab profile didn't load (covered all cases).** `services/apiClient.js`/`cloudTrainingApi.js` threw a status-LESS `Error`, so the `401/403 → re-login` branch never fired and an expired Supabase session left the tab half-loaded (0/0 credits, no login prompt); `TrainingPage.js` also lacked the `profileLoaded` gate InferencePage/WebApp have. Now thrown errors carry `.status` + `.detail`; the new `hooks/useMeProfile.js` is the single robust `/me` owner (401/403→signOut; 404→German "Profil nicht gefunden"; 5xx/network→backoff retry; HF auto-link); `TrainingPage` gained the gate + a retry card + a German note clarifying cloud-login vs the GUI HF token. DatasetSelector got a „Datensätze synchronisieren" button + surfaced (no longer swallowed) errors.

* **The 628 mock dataset rows are purged by a POST-DEPLOY manual MCP op, NOT a chain migration** — `supabase/data_ops/2026-06-08_purge_sweep_mock_datasets.sql` (commented-out `DELETE … WHERE discovered_via_sweep = TRUE`). TIMING: migrations apply at golden-order W1 (before the sweep-fix deploys at W2), so a chain migration would let the OLD sweep re-import (trainings has 21 RobotisSW + 1 Hotteok + 6 SvenBorodun author refs) in the gap. Run the documented backup → DELETE → verify ONLY after the migration-030 Cloud API is live. All 628 rows were sweep-discovered (zero legit); clean slate, HF repos untouched (no FK references `datasets`).

## Recent changes — post-v2.6.1 hotfix + hygiene batch + leLab program (2026-06-06/07 — shipped in v2.7.0)

* **`/vision/detect` was down since the Railway deploy resolved modal 1.x (`788287e`).** The vision route's class-method dispatch needed the modal≥1.x `modal.Cls.from_name(...)` lookup form (repro: `modal.Function.from_name("edubotics-vision", "OWLv2Detector.detect")` → `InvalidError`). Fixed + health-gate-verified on Railway. `cloud_training_api/requirements.txt` now pins **`modal>=1.4,<2`** — a pin-site to review deliberately before any modal 2.x bump. Same commit translated the remaining English `app/auth.py` + `routes/training.py` detail strings.
* **Hygiene batch (2026-06-06):** migration **027** closes migration-024's S2 TODO — the `workflow_versions` INSERT policy is now the GUC-backed predicate (direct PostgREST forgery of version history denied; the SECURITY DEFINER trigger and service-role API bypass RLS and are untouched; rollback file shipped). The **Jetson agent** got the GUI's `970905d` set-membership digest pre-check port (no more no-op pull on every agent start; 6 new unit tests). The floating **`:X.Y` Docker Hub tag now always re-points** on tag pushes (was stuck at X.Y.0 — `:2.5` froze at the 2.5.4 build; the retag existence-probe is bypassed for the minor tag only, validates live at the next release). **Inno Setup pinned 6.7.0** in release-installer. **`.gitattributes`** pins LF for `ROOTFS_VERSION` + `*.env.template` (Windows-runner checkouts shipped `"1\r\n"`; every current reader trims, no future reader has to). Both robot images **whiteout-strip base-inherited cruft** (.git trees, cargo caches, the stale upstream React tree incl. repo-deleted `TokenInputPopup.js`, `/opt/torch2trt/.git`) — audit hygiene only, registry size unchanged (bytes live in base layers). **`german-strings-lint` gained an AST step** (`.github/scripts/german_detail_lint.py`) over cloud-api `detail=`/`error_message=` in all three binding shapes — the gap that let auth.py ship English; it immediately surfaced + we fixed 23 legacy transliterations (teacher/workgroups) and 3 more English stragglers (the 429 rate-limit detail in `main.py`, admin self-delete + `Loeschanfrage` in `me.py`).
* **Operator decision (2026-06-06): docker-publish KEEPS its tag-push trigger.** The dual-fire with release.yml W4 (two ~45-min `--no-cache` builds per tag) stays accepted in exchange for faster raw-image availability — do not re-propose removal without new evidence.
* **leLab-comparison PR-8 (2026-06-07): a phone is now a 3rd camera (receiver in EduBotics.exe — the design leLab attempted with WebRTC and abandoned).** Schritt C gains „Handy als 3. Kamera": the GUI mints a user-scope self-signed cert via `scripts/new_phone_cert.ps1` (Windows `New-SelfSignedCertificate`, NO admin, NO new Python dep — PEM via PFX round-trip; UTF-8 BOM per the CI gate), serves a stdlib-HTTPS German capture page on `:8444` (getUserMedia → canvas → JPEG POST `/frame` ~10 fps, 2 MB cap → lock-protected newest-wins slot), and `camera_bridge` forwards the slot over the SAME multiplexed TCP wire as **cam_id 2** (`_ExternalSenderWorker`: ~2 s staleness + new-seq gate — never re-sends a dead phone's last frame). The phone NEVER touches WSL2/usbipd. Enabling the toggle emits the MANAGED `EDUBOTICS_CAMERA_NAMES=gripper,scene,phone` (off → 2 names; managed = a stale 3-name line can't orphan the publisher) and `camera_ingest_node` republishes `/phone/image_raw/compressed` with ZERO container change — verified safe: the node creates one publisher PER NAME at startup, the native-bridge healthcheck greps only `CAMERA_NAME_1/2`, and Phase-4 never consumes the names list. The phone's own screen is the student's preview. **Recording + React-grid listing of the phone stream are explicit NON-GOALS this round** (they require the per-robot `camera_topic_list` to become env-overridable and the `len(camera_topic_list)` recorder/inference gates reworked — triggers documented in the plan one-pager), as are QR codes (needs a dep) and auto-firewall rules (needs elevation; the German `netsh` hint is logged instead). +32 deps-free tests (slot semantics, frame validation, handler codes, config emission) — suite at 208.
* **leLab-comparison PR-7 (2026-06-07): live 3D URDF twin of the follower in the Record tab.** leLab's standout teaching feature, built on the asset we already owned: `tools/export_omx_urdf_for_web.py` copies the pre-expanded `open_manipulator_description/urdf/omx_f/omx_f.urdf` + its 8 STL meshes into `physical_ai_manager/public/omx-urdf/` (5.5 MB, `package://`→relative rewrite, `<collision>` dropped — offline classrooms, zero CDN). `src/components/UrdfTwin.jsx` (three 0.184 + urdf-loader 0.12.7, exact pins): lit scene + grid + OrbitControls, subscribes the bare global `/joint_states` through the rosConnectionManager singleton (ImageGridCell idiom; 100 ms throttle, depth 1) and mirrors `joint1..joint5 + gripper_joint_1` via `setJointValue`. **READ-ONLY — it never publishes; Rule §2 untouched.** Collapsible „3D-Ansicht" panel on RecordPage (default collapsed, state in `localStorage edubotics_urdf_open`), German „Wartet auf Gelenkdaten …" chip until the first sample, full WebGL/geometry disposal on collapse/unmount. The viewer is a SEPARATE lazy chunk (`UrdfTwin-<hash>.js`, ~163 KB gzip — three.js never enters the entry bundle the white-screen greps watch). 6 new vitest wire-contract tests (47 total). Spec one-pager lived in `docs/plans/` per the new process (non-goals with triggers: leader twin, drag-IK, inference-action preview).
* **leLab-comparison PR-6 (2026-06-07): the React manager is on Vite (CRA removed).** Spike verdict first: react-blockly turned out to be a DEAD dependency (never imported) and all `@blockly/*` plugins load via dynamic `import()` — the feared rollup-CJS-interop blocker didn't exist. `react-scripts 5.0.1` (deprecated, frozen webpack) is GONE (~770 packages pruned); Vite 8 (Rolldown/OXC — NOT esbuild; the JSX-in-`.js` levers are `build.rolldownOptions.moduleTypes` + `optimizeDeps.rolldownOptions.moduleTypes` + the SWC plugin's `parserConfig` hook for dev) with `@vitejs/plugin-react-swc`; tests run on vitest (41/41 — `setupTests.js` ships a `globalThis.jest = vi` shim; the two `jest.mock` suites converted to `vi.mock`, whose lazy factories make the `mock*`-var pattern stable, not accidental). **Behavioural-parity invariants** (don't "modernise" these away): `build.outDir='build'` + CRA's `static/js|css/` output layout (both Dockerfiles' `COPY /app/build` and BOTH nginx configs incl. the `/static/` immutable-cache rule stay byte-untouched); the `define` shim inlines `process.env.REACT_APP_*` AS LITERALS from the Node env at build time, so the Docker `--build-arg` plumbing and the white-screen guard property are unchanged; `eslint` + the full `eslint-config-react-app@7` plugin chain are now EXPLICIT devDependencies (they were transitive via react-scripts); sourcemaps off via `build.sourcemap:false` (replaces `GENERATE_SOURCEMAP`). **All SIX bundle-grep guards** moved to a path-agnostic `grep -r` on the nginx html root (ci.yml ×2, docker-publish smoke, build-images.sh ×2, and `railway-deploy-teacher-web.yml` — the 6th site gates the LIVE Railway deploy and was caught by the adversarial review after the migration initially missed it). `prebuild` (the Workshop block-sync contract) still gates the build via the npm lifecycle. StrictMode stays off. `public/index.html` deleted (root `index.html` is the Vite entry).
* **leLab-comparison PR-5b (2026-06-07): migration 029 — Jetson inference run records.** Jetson sessions are ephemeral (volume + container logs wiped on disconnect) — when a student's run failed, nobody could later see why. The React app (it watches /task/status and holds the student JWT) now POSTs ONE compact record per finished Jetson run via `POST /jetson/inference-runs`: start on entering INFERENCE_LOADING/INFERENCING with a Jetson connected, finalize as `stopped` on leaving or `error` with the German TaskStatus.error. **Write is STUDENT-SELF ONLY** — the route keys the row to the verified JWT profile (`student_user_id`, `classroom_id`), NEVER to body fields (Rule §4; covered by an explicit IDOR contract test that smuggles attacker ids through the body). Bounded retention (newest 50/student, best-effort sweep on insert). Teachers read them per student (`GET /teacher/students/{sid}/inference-runs`, `_assert_student_owned`) in a new „Inferenz-Läufe" drawer section. Migration 029 table has RLS enabled with NO permissive policies (service-role API + asserts are the only path); rollback ships. Schema probe extended.
* **leLab-comparison PR-5a (2026-06-07): migration 028 — full training logs + mid-training checkpoints (teacher forensics).** A failed Modal run kept only a 2 KB truncated `error_message`; now the worker uploads the FULL stdout as `training_log.txt` into the private HF model repo it already owns (zero new infra) on every terminal path (failed/timeout/upload-failed/succeeded), and a `checkpoint watcher` thread mirrors each intermediate `checkpoints/<step>/pretrained_model` to the repo as LeRobot writes them (upstream defaults `save_checkpoint=True`, `save_freq=20_000` — bounded ≤25 uploads at MAX_STEPS; best-effort, never changes the job outcome). **Migration 028** adds `trainings.log_url` and re-emits `update_training_progress` with `p_log_url` — the new parameter CHANGES THE SIGNATURE, so the old 7-arg function is DROPped (an overload would make PostgREST rpc() ambiguous) and the 010 terminal-state guard is preserved VERBATIM (log_url written only inside the same guarded terminal UPDATE; rollback file restores the 7-arg original). Schema probe extended (`trainings.log_url`). Teacher web: the StudentTrainingHistoryDrawer links „Vollständiges Protokoll öffnen" and lists „Zwischenstände" via the new teacher-only `GET /teacher/students/{sid}/trainings/{tid}/checkpoints` (ownership-asserted, Hub `list_repo_files` with the leLab `checkpoints/<step>/pretrained_model/config.json` regex + 30 s TTL cache). Students still see only the German progress bar.
* **leLab-comparison PR-4 (2026-06-07): live camera previews at role assignment + arm-config rehydration.** (1) **Preview-before-commit**: selecting cameras in Schritt C now shows a live ~5 Hz thumbnail per camera next to the Greifer/Szene combos — two identical-serial Innomakers were previously assigned BLIND („Kamera 0/1"), and a gripper↔scene swap silently corrupts every recorded dataset. Rendering is tk.PhotoImage fed raw binary PPM (numpy BGR→RGB + 2× subsample) — deliberately NO Pillow dependency. Strict lifecycle (the leLab 5-revert contention class): previews stop before the capture bridge claims the devices at „Umgebung starten", before any camera rescan, on selection change, and on window close; open-once-poll-close, MSMF backend. (2) **Arm rehydration**: GUI launch now runs `device_manager.fast_rehydrate_arms` — attach (idempotent) + by-id presence check ONLY, skipping the scanner container and the serial pings. The saved LEADER_PORT/FOLLOWER_PORT↔role binding is trusted because ROBOTIS arms expose DISTINCT stable by-id serials (the identical-serial pathology is camera-only); ANY mismatch silently falls back to the full scan, and a completed manual scan is never overwritten. Status labels show „Wiederhergestellt: …". 4 platform-agnostic contract tests (no-scanner/no-ping contract, fallback paths, bail-before-attach on equal/empty saved paths).
* **leLab-comparison PR-3 (2026-06-07): inference pre-flight, audio cues, crash markers, GPU hygiene.** (1) **Inference pre-flight**: START_INFERENCE reads the checkpoint's config.json (`InferenceManager.read_policy_summary`) and rejects in German BEFORE any timer starts on TWO contracts: a camera mismatch (naming expected vs available — previously a missing camera tore the run down mid-flight with a RuntimeError; empty `input_features` checkpoints pass) and a language-conditioned policy (`LANGUAGE_CONDITIONED_POLICY_TYPES` = smolvla/pi0/pi0_fast/pi05) started with an EMPTY Aufgabenanweisung. `validate_policy`'s failure strings germanized (they ride response.message into a student toast). The Aufgabenanweisung field carries a static German hint. (2) **Audio cues** (start beep existed): falling two-tone when an episode leaves RECORDING, triple beep in the last 3 s before auto-save (once per episode), and a persisted „Ton"-toggle in ControlPanel (`localStorage edubotics_audio_muted`, read per event). (3) **Recording crash marker**: a SIBLING `<dataset>.session.json` (never inside the dataset — push_to_hub uploads the folder verbatim) written at session start + each episode save, cleared by a successful finalize. ARMED ONLY for recording sessions (`_session_marker_enabled`, set by the node for START_RECORD + record_inference_mode) — the inference timer also drives `record()`, and a pure inference run must never plant a false "Aufnahme unterbrochen" marker; on the next robot-type init the node publishes ONE delayed German notice naming interrupted datasets ("…unvollständig — bitte im Daten-Tab prüfen"). DETECT+INFORM ONLY — finalizing a crashed session is impossible (the buffered episodes died with the process), nothing auto-deletes. Marker helpers are construction-independent telemetry (getattr-guarded; a marker failure can never block recording or finalize). (4) **GPU hygiene**: `clear_policy()` now `torch.cuda.empty_cache()` + `gc.collect()` (stop/error paths only — matters on the shared Jetson across student checkpoint reloads, no-op on student PCs). (5) **CollisionModal remedy escalation**: after 2 failed homing attempts an inline-SVG diagram (bundled, offline-safe — never hot-linked) shows the remove-the-obstacle fix. (6) **„Neuestes Modell laden"**: InferencePanel offers the student's latest succeeded training as a one-click download prefill (PolicyDownloadModal gained `initialRepoId`).
* **leLab-comparison PR-2 (2026-06-07): INFERENCE_LOADING phase + per-joint homing telemetry (ONE interfaces rebuild).** `TaskStatus.msg` gains `INFERENCE_LOADING = 10` and `float32[] joint_dist_to_home`. START_INFERENCE now publishes the loading phase IMMEDIATELY and runs `load_policy()` (10-30 s first time) eagerly on a plain daemon thread (`_eager_load_policy`) — deliberately NOT on the service callback (default MutuallyExclusiveCallbackGroup → would starve heartbeat/status, the documented "disconnected"-flicker class) and NOT left to the FPS timer's lazy path (student stared at a frozen arm with a stale phase). The timer skips ticks while `_inference_policy_loading` is set (also serialises against its lazy-load fallback — no double load); a failed load tears down with a German error. React: InferencePage overlays „Modell wird geladen & Roboter verbindet …" on phase 10; `taskPhases.js` mirrors the int (enum-parity guards it — now 11 phases / 5 getattr fallbacks). The collision monitor publishes per-joint |pos−home| (getattr-SAFE field set: pre-rebuild compiled interfaces lack the field and the safety publish must keep flowing) and the CollisionModal renders a 5-joint G1-G5 strip (✓ at ≤0.10 rad = HOME_ARRIVED_TOL_RAD, else remaining degrees) during the homing glide — read-only telemetry, never part of the recovery state machine (Rule §2 scope unchanged). +4 contract tests (stale-interface publish survives; fresh interface carries 5 floats; per-joint/max agree; no-sample publish clean).
* **leLab-comparison PR-1 (2026-06-07): the v2.1-vs-v3.0 data_editor bug is FIXED + data-safety batch.** The Daten-tab delete/merge ran v2.1 per-episode surgery against the v3.0 datasets the v2.5.0 recorder writes (instant FileNotFoundError, worst case corruption — the most data-destructive student path). Now `communicator.dataset_edit_callback` gates by POSITIVE v2.x detection (`data_editor_v3.is_v21_dataset`, NOT the negation of `is_v3_dataset`): a dataset that positively declares a v2.x `meta/info.json::codebase_version` routes to the legacy editor, EVERYTHING else (v3.0, a missing path, OR a v3 dataset whose info.json is truncated/unreadable so its version can't be confirmed) routes to the new `data_processing/data_editor_v3.py` — keying on `is_v3_dataset` instead let a v3.0 dataset with a corrupt info.json fall through to the destructive legacy editor (English FileNotFoundError on the single path; silent no-op + info.json clobbered to `{}` + false success on the multi-episode batch path; fixed 2026-06-20). `data_editor_v3` DELEGATES to upstream `lerobot.datasets.dataset_tools` (`delete_episodes`/`merge_datasets`, lerobot 0.5.1 ships them v3.0-aware) with explicit `output_dir`/`repo_id` (the upstream defaults write a `_modified` SIBLING), then build-tmp → verify → `src→.bak_edit` → promote → re-verify → drop-bak atomic swap (restore-on-any-failure; stale `.tmp_edit`/`.bak_edit` from a crash are cleared). Mixed-version OR corrupt-member merges are refused in German; all v3 failures surface as German `DataEditError` messages through `response.message`. The legacy v2.1 class is byte-untouched. 20 deps-free contract tests (`tests/test_data_editor_v3_gate.py`, sys.modules-stub pattern) cover routing (incl. corrupt-info.json → v3, not legacy), swap ordering, promote-failure rollback. Lazy lerobot imports keep the module compileall/test-safe (torch is container-only). Rode along: **uninstall consent** (`ConfirmDistroWipe` in the .iss — `wsl --unregister` destroyed all volumes silently; default is now **Nein/preserve** so `/SUPPRESSMSGBOXES` never wipes), the **Factory Reset button finally exists** (`docker_manager.factory_reset()`: compose down → suffix-matched `docker volume rm`, distro survives; GUI „Daten zurücksetzen" with German consent — CLAUDE.md had referenced it since v2.5.0 without an implementation), **precise German HF-auth errors** (invalid/expired token → „…Schritt D…" hint via a same-process `_last_hf_failure_reason_de` side-channel; worker upload/download toasts germanized — they were English on a student surface), and the Daten-tab sections got a **name-based LocalDatasetQuickPick** (Benutzer→Datensatz dropdowns over the existing get_user_list/get_dataset_list services; browse modal stays as fallback) + German UI sweep (sections were English).
* **leLab-comparison PR-0 (2026-06-07): 4 new CI guards + workflow hardening + hygiene.** New ci.yml jobs `enum-parity` / `secret-scan` (gitleaks) / `react-lint` (blocking, backlog fixed same PR: 19 problems incl. the StudentApp jetsonId stale-dep → latest-value ref) / `actions-security` (zizmor, baseline 0 findings) — details in the CI-guardrails section. Every workflow checkout (35 — the 31 pre-existing + the 4 new jobs') got `persist-credentials: false`; workflow-level write permissions moved to per-job grants (release.yml documents the caller-must-superset-callee startup-failure rule at each grant site); two `${{ }}`-into-script injections fixed via env indirection. Deleted the dead ZMQ pair `inference/server_inference.py`+`client_inference.py` (never instantiated; COPY-wholesale propagates the deletion). Fixed the MSMF-vs-DirectShow doc drift (this file, win_camera docstring, gui/requirements.txt — code default is `CAP_MSMF`, DSHOW is the env rollback). Repaired the silently-rotten `jetsonClient` beacon tests (jsdom navigator is getter-only → the old `global.navigator =` mock no-op'd; 2 tests failed + 1 passed vacuously, invisible because CI's prebuild only runs the Workshop block tests) and deleted the CRA boilerplate `App.test.js`. Adopted the `docs/plans/` transient spec-before-code scaffold (see "Spec-before-code for multi-layer features").

## Active initiative — full browser migration (started 2026-06-07, spike-gated)

**Goal (user-set 2026-06-07):** retire the `.exe`/WSL2/Docker student stack entirely and move EVERY student-facing function into a pure Chromium browser app (`app.edubotics.de`) — student opens Edge/Chrome, plugs arms + cameras into the PC, logs in, and Aufnahme → Training → Inferenz (Jetson) → Daten → Roboter Studio all work exactly as today, zero install. The `.exe` keeps working through the program and is retired only after a full classroom pilot on the browser path passes. **Master plan + phase one-pagers live in `docs/plans/2026-06-07-browser-migration-program.md`** (gitignored/throwaway per the spec-before-code process); durable invariants graduate HERE as phases ship. This section is the durable anchor.

**The four locked decisions (2026-06-07):**
1. **100 Hz policy = behavior-equivalent + spike gate.** 100 Hz follower *writes* are certain (WebSerial writes are unbuffered); leader *reads* target 100 Hz, floor 60 Hz, plus servo-side time-based-profile smoothing if needed. The reference-rig spike MUST prove teleop feel is indistinguishable AND the recorded dataset is byte-equivalent before any product code is written. Spike fails ⇒ STOP and re-architect.
2. **HF token = HYBRID.** Browser holds the student's fine-grained token (pasted once, localStorage, like Benutzer-ID today) for direct browser↔HF dataset upload/policy download via `@huggingface/hub` (LFS multipart works in-browser); the cloud ALSO stores it encrypted (Supabase) for server-side jobs (the new Modal dataset-edit job on private repos; future teacher forensics).
3. **Rollout = parallel + phased, END STATE IS FULL BROWSER.** No permanent dual-product. Phases ship behind flags alongside the untouched `.exe`.
4. **Chromium-only (Edge/Chrome)** for hardware pages (WebSerial is Chromium-exclusive; Windows 11 ships Edge). Training/teacher/dashboard pages stay browser-agnostic; a German hint page catches Firefox/Safari on hardware pages.

**Ground-truth corrections from the 2026-06-07 study (these change how the codebase reads — all file:line-verified):**
- **The classroom Jetson drives its OWN follower arm + its OWN 2 cameras** (udev `/dev/edubotics-follower`/`-gripper-cam`/`-scene-cam`, `docker-compose.jetson.yml`), under a STRICT one-student-at-a-time exclusive lock (`claim_jetson` P0030 compare-and-swap; owner-pinned `:9091` rosbridge proxy; session volumes wiped on release). It is NOT and cannot be the classroom *recording* hub (the lock serialises 30 students). Today's "Jetson inference" = the React app re-points its rosbridge at `ws://jetson-ip:9091` — which only works because the page is served from `http://localhost`; a cloud HTTPS page cannot open `ws://LAN-IP` (mixed-content), so the browser migration MUST move this to **WebRTC DataChannel** (rosbridge-JSON-over-DC, cloud signaling, JWT+owner-check preserved, TURN fallback for school-Wi-Fi AP isolation).
- **The leader arm is torque-free/limp by design** — shipped overlays do NOT spawn gravity compensation (`overlays/omx_l_leader_ai.launch.py::robot_controller_spawner` lists broadcasters only; `omx_l.ros2_control.xacro` has `Goal Current` commented + `Torque Enable 0`). The browser teleop loop = read-leader + write-follower only; no torque control to port. (CLAUDE.md Rule §2 + the v2.6.1 entry were corrected 2026-06-07; the "enable gravity compensation" comment in `docker/open_manipulator/Dockerfile`'s leader block is still stale — fix on next touch.)
- **Only the teleop mirror truly runs at 100 Hz.** Recording = 30 Hz (`task_info.fps` timer), inference = 20-30 Hz (on the Jetson), collision = time-based 150 ms debounce (rate-portable as `debounce_ticks = round(0.15·rate)`). The dataset never contains 100 Hz data. So the 100 Hz question is ONLY about teleop feel + the leader read backing it.
- **Arms connect via OpenRB-150 (USB VID 2F5D, CDC-ACM)**, not FTDI U2D2 (FTDI is the legacy udev fallback). CDC has no FTDI 16 ms latency timer, so 100 Hz browser reads are plausible (but UNPROVEN — no Dynamixel-Protocol-2.0-over-WebSerial prior art exists anywhere; lerobot.js/bambot are Feetech-only at ~10-30 Hz teleop). Legacy FTDI rigs cap ~62 Hz reads at default driver settings → one-time Device-Manager latency=1 ms is the documented IT fix for those only.
- **Training + teacher-web are already 100% browser-native** (React → cloud API with the Supabase JWT → Modal → HF; zero local deps verified). The only delta for a cloud-served student app is appending its origin to the Railway `ALLOWED_ORIGINS` env (wildcards are boot-rejected) — and a `?cloud=1` mode already exists that skips all rosbridge init and hides `hardwareOnly` tabs.
- **Local-PC student inference effectively does not exist** (the Inferenz tab requires a Jetson; `load_policy()` is GPU-gated). Nothing to port there.

**Target architecture (condensed):** Browser (extends the existing React codebase, new mode) holds — WebSerial ×2 OpenRB (a NEW `@edubotics/dxl-web` Protocol-2.0 driver: CRC-16, byte-stuffing, sync/fast-sync read, sync write) running a self-clocked teleop Worker loop (100 Hz write / ≥60 Hz read, the production 3 s quintic boot-sync, the collision-detector port, HOME/RESUME state machine, torque-off on `pagehide`, visibility-hidden ⇒ safe-stop per Rule §2); getUserMedia ×2 USB cams + phone-as-cam-3 over WebRTC P2P; a NEW in-browser **LeRobot v3.0 recorder** (WebCodecs H.264 — matches today's `vcodec='h264'` — + Mediabunny mux + parquet-wasm + `stats.json` with q01..q99 quantiles + OPFS staging with `persist()` + a crash journal ≙ the `.session.json` marker + the mandatory `v3.0` git tag on the HF repo); Blockly unchanged + a JS interpreter port (13 statement + 9 value handlers) with onnxruntime-web/wasm CV. Cloud adds: CORS origin, WebRTC signaling endpoints, the encrypted token vault, a Modal CPU dataset-edit job, optional TURN. Jetson stack unchanged + a WebRTC peer sidecar (Pion/libdatachannel, NOT aiortc for frame traffic) bridging the DataChannel ⇄ loopback `:9090`.

**Phases + gates:** **P0** spike (NOW — gates everything) → **P1** cloud student app (login/Training/Daten registry; the easy, zero-risk win) → **P2** Jetson Inferenz over WebRTC → **P3** teleop + in-browser recorder (the big build; gated on P0 + a byte-diff-vs-Python-recorder + a real Modal training run) → **P4** Roboter Studio port (calibration's `calib3d` hand-eye in opencv.js is the risk item; fallback = Jetson-assisted calibration) → **P5** classroom pilot + retire the `.exe`.

**P0 spike harness: `tools/browser-spike/index.html`** (self-contained, dependency-free, syntax-validated; English operator UI — not a student surface). Run on the reference rig in Edge: measures real OpenRB sync-read Hz, dual-port mirror loop feel, telemetry-interleaved rate, background-tab throttling, 2×getUserMedia delivered fps + 2×WebCodecs H.264 encode. Has built-in safety (follower-only torque, quintic boot-sync, EEPROM-limit clamps, SPACE/`pagehide` torque-off, EEPROM Drive-Mode save/restore for the time-based-profile test). **Gate G0:** mirror ≥60 Hz sustained (target 100, p99 < 1 cycle) + feel sign-off + telemetry-interleaved ≥50 Hz + both cams ≥24 fps with encode keeping up. See `tools/browser-spike/README.md` (note: usbipd-**attached** arms are invisible to Windows/WebSerial — replug or `usbipd detach` first; the EduBotics environment must be stopped so the container stack releases the ports).

**Top risks (full register in the plan):** OpenRB read rate < 60 Hz from browser (G0 kills/redirects early); `stats.json` drift ⇒ trains-but-badly (byte/stat-diff harness + Modal-train gate); Chrome Local Network Access gating LAN WebRTC post-147 (mitigate via the `LocalNetworkAccessAllowedForUrls` MDM policy + Ethernet-wired Jetsons); school-Wi-Fi AP isolation (TURN control fallback); OPFS eviction (`persist()` + upload-early); WebCodecs color-space shift vs the OpenCV path (pin bt709/limited + A/B train compare). Two parallel IT lead-time items: confirm managed-Edge/LNA-policy deployability, and get classroom Jetsons onto Ethernet.

## Recent changes — v2.6.1 (2026-06-05)

* **Compose image pinning finally bridged into the GUI-managed `.env` (`2da5b22`).** Nothing ever wrote `IMAGE_TAG` into the `--env-file` compose reads — clean installs silently ran `:latest` (re-downloading ~9 GB the installer had already pulled pinned, drifting past the .exe), and a stale hand-pinned tag from a validation session survived `.env` regeneration forever (broke „Umgebung starten" with `manifest unknown` on the reference rig after the 2.6.0 upgrade wiped the local image). `IMAGE_TAG` is now a MANAGED key — see the dedicated bullet under "Critical architectural choices".
* **Installer upgrades no longer destroy the distro + Docker volumes (`537bb36`).** `import_edubotics_wsl.ps1` used to `wsl --unregister` unconditionally on every upgrade (datasets/HF cache/calibration gone). Now gated on `wsl_rootfs/ROOTFS_VERSION` (baked into the rootfs as `/etc/edubotics-rootfs-version`; tarball sha can't gate — CI rebuilds it non-reproducibly every release) with a German consent MsgBox when a real re-import is needed; `-Force` restores the old behavior. New CI job `rootfs-version-guard` fails any `wsl_rootfs/` change without a version bump. Distros from ≤2.6.0 installers have no marker → their FIRST 2.6.1 upgrade still re-imports (with consent) — release notes warn students to upload datasets first.
* **Auto-pull digest pre-check actually fires now.** Layer 2 of the 2.2.4 hardening compared the remote amd64 CHILD manifest digest against the local RepoDigest (the manifest-LIST digest for buildx pushes) — never equal, so every GUI launch logged a false „Update verfügbar" and did a no-op pull. `_get_remote_digest_candidates()` (buildx imagetools, legacy probe as fallback) returns both shapes; comparison is set membership.
* Smaller: `RESUME_TELEOP` dispatch got the same getattr fallback as `HOME_FOLLOWER` (a bare attribute under pre-rebuild compiled interfaces broke ALL of `/task/command`); `/collision_flag` consumer list corrected (leader broadcaster only — the leader gravity-compensation controller is NOT spawned in the shipped overlays, see Rule §2 and the 2026-06-07 verification); `.env.template` refreshed to current reality; canonical Docker tag set documented correctly (`X.Y.Z`, no `v` prefix).

## Recent changes — v2.6.0 (2026-06-04)

* **Teleop force/collision e-stop, student-paced two-step recovery (the ONE sanctioned Rule §2 software guard).** During teleop/recording, pressing the follower against an object trips a per-joint over-force detector → the follower freezes + relaxes in place (NO auto-home) → React modal Schritt 1 „Hindernis entfernen + Follower in Grundstellung fahren" (`SendCommand.HOME_FOLLOWER=9`, verified glide) → Schritt 2 „Leader angleichen + Teleoperation fortsetzen" (`RESUME_TELEOP=8`, strictly refused until homed). Gated OFF during inference. Hardware-validated 2026-06-04 (7 live cycles). Full mechanics under "Critical architectural choices"; first shipped attempt (`96f5ee0`, in `:latest` until v2.6.0) **bricked the follower** — see the entry for the five on-rig findings.
* **React rosbridge singleton hardened**: `rosConnectionManager.getConnection('')` (a stale empty-URL closure from an early render) used to tear down the healthy websocket AND poison the reconnect loop (`intentionalDisconnect` + empty `url`) — every live UI update (task status, heartbeat, collision modal) died ~10 s after page load until a manual reload. Now an unset URL fails the single call and can never touch the singleton. `index.js` no longer wraps in `React.StrictMode` (dev-only double-mount broke the subscription lifecycle in `npm start`; production builds were always unaffected).

## Recent changes — v2.5.0 (2026-05-28)

* **LeRobot bumped v0.2.0 (SHA `989f3d05`) → v0.5.1 (PyPI pin).** Adopts upstream `streaming_encoding=True` (replaces our v2.4 JPEG-in-RAM hack), the `predict_action` + `make_pre_post_processors` inference pipeline (replaces bare `select_action` which returns garbage without the processors), and the new `pi05` (Pi-0.5) policy. Dataset codebase_version `v2.1` → `v3.0`. Existing student v2.1 datasets are NOT compatible — students re-record. Pre-v2.5.0 trained checkpoints lack `policy_preprocessor.json` / `policy_postprocessor.json` and cannot be loaded by the new inference path — students re-train. See commits `7842c81`..`<current HEAD>` for the 5-phase rollout.
* **On-device training deleted.** Modal Cloud is the only training path. `physical_ai_server/training/` and `physical_ai_server/evaluation/` directories are gone; `user_training_interaction_callback` returns a German "Cloud-only" stub.
* **SmolVLA hidden on aarch64 hosts.** Upstream bug #3636 (Jetson Orin SmolVLA produces wrong actions vs x86_64) gates SmolVLA out **server-side** in `inference_manager.py::get_available_policies()` (`platform.machine() == 'aarch64'`) — NOT in the React dropdown. The server gate is stronger: `validate_policy()` also rejects a SmolVLA checkpoint at inference-load on aarch64. The React `PolicySelector.js` only filters by `REACT_APP_ALLOWED_POLICIES`; it has no `platform.machine()` check.
* **Recording state machine ported to the v0.5.1 writer model (v2.5.0 follow-up).** LeRobot v0.5.1 moved the in-flight `episode_buffer`, `start_image_writer`, and the streaming encoder off `LeRobotDataset` onto `self.writer` (`DatasetWriter`). `data_manager.py` still uses the pre-v0.5.1 call shapes, so `LeRobotDatasetWrapper` (overlay + source mirror, kept byte-identical) now bridges them: an `episode_buffer` property (get/set → `writer.episode_buffer`; setting `None` is safe — upstream `add_frame` lazily recreates it), an `add_frame(frame, task=None)` override that folds a legacy 2nd-positional `task` into the dict, and a `start_image_writer` shim that forwards to the writer. Without these, the first episode `save()` raised `AttributeError`/`TypeError` and no dataset was ever produced. The v2.1-layout video verifier in `data_manager._verify_saved_video_files` was rewritten for the v3.0 concatenated layout (`videos/<key>/chunk-NNN/file-NNN.mp4`) — the old per-episode path check false-positived "neu aufnehmen" on every episode. **The port also added the mandatory `dataset.finalize()` step** (`data_manager._finalize_dataset()`, called at the two `record()` terminal states — the `'finish'` state and the count-cap fallback — before `_upload_dataset`). v0.5.1 keeps the data `ParquetWriter` open and buffers per-episode metadata (`DatasetMetadata._metadata_buffer`, size 10) until `finalize()`; without it a recording of <10 episodes shipped a footer-less (unreadable) data parquet and NO `meta/episodes/*.parquet` at all — yet `info.json` + the mp4s still looked valid, so `_verify_saved_video_files`/`_check_dataset_exists` and the unit tests all passed while Modal training (and any local re-read) failed on the corrupt dataset. `_finalize_dataset()` is idempotent and gates the upload (a failed finalize surfaces a German `_last_warning_message` and skips the upload, never shipping an incomplete dataset). Regression coverage: `robotis_ai_setup/tests/test_lerobot_dataset_wrapper.py` and `robotis_ai_setup/tests/test_data_manager_finalize.py` (the migration deleted the only recording test, `test_lerobot_stats_contract.py`, with no replacement). LeRobot extras corrected `[pi0,…]` → `[pi,…]` (v0.5.1 has no `pi0` extra) across all 3 install sites + the thin overlay. React `REACT_APP_ALLOWED_POLICIES` default fixed to `…,pi0_fast,pi05,…` (was `pi0fast`, no `pi05`) so the teacher-web dropdown shows the renamed/new policies.


---

> The section below is the archived "Known issues + open work" ledger exactly as it stood in CLAUDE.md (self-dated 2026-05-20; struck-through items were fixed in place). The curated still-open list lives in `CLAUDE.md`.

## Known issues + open work

State as of 2026-05-20 post commit `16b8378` + `de7d635`. Confirm against current files before acting — these may be fixed by the time you read them.

### Pipeline-level — still open

- **Docker builds use NATIVE per-arch runners — no QEMU.** `docker-publish.yml::build` matrix: `amd64` → `ubuntu-latest` (x86_64), `arm64` → `ubuntu-24.04-arm` (aarch64-native, GA 2025-01). `setup-qemu-action` is intentionally absent; `smoke-test` asserts `uname -m` matches the matrix arch as a belt-and-suspenders check. `build-images.sh` branches on `PLATFORM` (default `amd64`): `arm64` sets `DOCKER_BUILDX_ARGS="--platform linux/arm64 --push"` and pushes to the separate Jetson repos (`nettername/*-jetson`); the manager image is amd64-only and is skipped on arm64. Two non-redundant guards keep the matrix green:
  - **`jlumbroso/free-disk-space@54081f1` runs ONLY on amd64** (`if: matrix.platform == 'amd64'`). The amd64 `physical-ai-server` image is ~15.5 GB; `ubuntu-latest` ships ~14 GB free. The strip (android+dotnet+haskell+large-packages+swap, ~31 GB reclaimed) is what makes `--no-cache --pull` survive. arm64 image is ~7.4 GB and fits — skipping the strip there saves ~2 min/build. Remove the step entirely and amd64 OOM-disks at ~70%; remove the `if:` gate and arm64 wastes 2 min for nothing.
  - **`fail-fast: false`** keeps one arch's failure from killing the other mid-flight.
  - Fallback if `ubuntu-24.04-arm` ever leaves the free GHA tier for public repos: add `docker/setup-qemu-action@<pinned-sha>` before `setup-buildx-action` and drop the `ubuntu-24.04-arm` runner. Expect 5-8× slower arm64 builds (~90 min vs ~15 min) and FP / glibc-string edge cases that diverge between real silicon and `qemu-user`. Cross-ref: the first "Pipeline-level — still open" finding in this section.
- ~~**`tools/modal-cleanup.sh` regex doesn't match** the truncated CLI output~~ → **FIXED**: the script now uses `modal {app,secret,volume} list --json` + python3 JSON parsing (see its header comment), so truncated names like `example-mcp-…` no longer drop out of the match. It is runnable as-is.
- **Supabase PR-branch flow is gated, never runs by default** — Branching is not enabled on the project (Pro+ feature). The `apply-branch` and `teardown-branch` jobs in `supabase-migrate.yml` are gated behind the GHA repo variable `vars.SUPABASE_BRANCHING_ENABLED` (Settings → Secrets and variables → Actions → **Variables** tab, not Secrets). With the variable unset (or anything other than the exact string `true`), both jobs skip cleanly on every PR — PR checks stay green instead of perpetually red. To turn the flow on, the operator must do BOTH: (1) enable Branching in the Supabase dashboard (Project Settings → Branching, requires Pro+), and (2) set the GHA repo variable `SUPABASE_BRANCHING_ENABLED=true`. Flipping only one of the two will not start the flow. `apply-production` is unchanged and continues to apply migrations on `push` to `main`.

- **Installer upgrades used to DESTROY the student's Docker volumes — FIXED in-repo 2026-06-05, ships with the next release.** `import_edubotics_wsl.ps1` used to unconditionally `wsl --unregister EduBotics` on every upgrade, deleting the distro VHDX and with it `ai_workspace`, `huggingface_cache`, `edubotics_calib` (confirmed live on the reference rig: 2.5.x→2.6.0 left zero volumes). The fix is a **rootfs version gate**: `wsl_rootfs/ROOTFS_VERSION` (repo file, single source of truth) is baked into the rootfs as `/etc/edubotics-rootfs-version` by `build_rootfs.sh`/Dockerfile (the tarball sha256 can NOT be the gate — CI rebuilds the tarball every release, so its bytes are never reproducible). On upgrade, both `robotis_ai_setup.iss::ShouldImportDistro` (Inno-side, shows a German consent MsgBox naming exactly what a re-import deletes) and the PS script itself (re-checks, so manual runs behave identically; `-Force` restores the unconditional wipe) compare shipped vs in-distro stamps and skip unregister+import on a match — pinned-image pulls still run into the preserved distro. **Maintainer discipline: bump `ROOTFS_VERSION` whenever ANYTHING under `wsl_rootfs/` changes** (Dockerfile, wsl.conf, daemon.json, start-dockerd.sh, udev rules) — enforced since 2026-06-05 by the `rootfs-version-guard` ci.yml job (operator-approved). Caveats: distros imported by installers ≤2.6.0 lack the marker, so the FIRST upgrade to a fixed installer still re-imports (with consent) — release notes must warn students to upload datasets first; silent installs with `/SUPPRESSMSGBOXES` take the dialog default (Yes = wipe). A student who DECLINES the dialog keeps the old marker-less distro fully working (new pinned images still pull into it) and is simply re-prompted on every later upgrade until they accept — never silently wiped.
- **Absorbed-upstream C++ sits outside the parity gate's view.** `image-source-parity` (open-manipulator branch) verifies only `overlays/*` by sha256. Unmodified absorbed-upstream sources — e.g. `om_joint_trajectory_command_broadcaster`, whose stock `/collision_flag` skip-publish logic the v2.6.0 e-stop relies on — reach the image via the Robotis base-image clone (verified byte-identical to HEAD 2026-06-05, incl. the compiled `.so` symbols). If such a file is ever EDITED in-repo, it must be added to the overlay chain (Rule §3) or rebuilt into the base image; the parity gate will NOT flag the drift today.

### Pipeline-level — FIXED in `16b8378` (do NOT reintroduce)

- ~~`supabase-migrate.yml` CI is broken at the sed-extract password step~~ → replaced with `python3 -c "import urllib.parse..."` in both `apply-branch` and `apply-production`. CI now applies migrations correctly.
- ~~`release-installer.yml` races `release.yml` on tag push~~ → `release-installer.yml` is now `workflow_call`-only and invoked as W5 of `release.yml` after W4 docker success.
- ~~`docker-publish::cleanup_dirty_tags` is dead code (`== 'true'` boolean compared to string)~~ → now uses `fromJSON(inputs.cleanup_dirty_tags || 'false')`.
- ~~Health-gate polls accept any 200 (verifies old pod, not new deploy)~~ → both Railway workflows now assert `body.commit == github.sha` from `/health` / `/version.json`.

### Image-level — Dockerfile-fixed in `16b8378`, awaits next docker-publish to materialize on registry

- ~~~6 GB of upstream build cache + 1.2 GB rustup + 962 MB puccinialin~~ → final `RUN rm -rf /root/.cache /root/.rustup /root/.cargo` appended to `physical_ai_server/Dockerfile`.
- ~~334 MB `.git` directories under `/root/ros2_ws/src/`~~ → `find … -name .git … -exec rm -rf {} +` in the same RUN layer.
- ~~`/opt/talos_system_manager` (216 MB) unused by EduBotics~~ → `rm -rf /opt/talos_system_manager` + scrubs the PYTHONPATH from `/root/.bashrc`.
- ~~Source maps in manager images (~15 MB)~~ → `ENV GENERATE_SOURCEMAP=false` before `npm run build` in both `Dockerfile` (student) and `Dockerfile.web` (Railway).
- ~~No `org.opencontainers.image.*` labels on any image~~ → `OCI_LABELS=("--label" "org.opencontainers.image.revision=$BUILD_ID" ...)` appended to every `docker buildx build` in `build-images.sh`; cloud-api Dockerfile carries the same labels.
- **Re-verify the cache strip after next docker-publish run** — registry tags from before `16b8378` still carry the bloat. Expected `:latest` shrink: 15.09 GB → ~9 GB on `nettername/physical-ai-server`.

### Image-level — still open

- **PyTorch version drift**: ~~Rule §5 above mentions `cu121`. The actual amd64 image ships `torch==2.7.0+cu128`. Either Rule §5 is stale OR an unintended upgrade slipped past.~~ **RESOLVED 2026-05.** Rule §5 was ambiguous — Modal worker is cu121 (deliberate, GPU), student image is cu128 (inherited from Robotis base, CPU at runtime). Both are correct. Rule §5 now distinguishes the two surfaces explicitly. No code change needed.
- ~~**Cross-arch package drift**: `safetensors 0.7 (amd64) vs 0.8.0rc (arm64)`, `protobuf 6 vs 7`, `pillow 12.1 vs 12.2`.~~ **RESOLVED 2026-05.** Both the `Dockerfile.arm64` base and the thin overlay `Dockerfile` pin `safetensors==0.7.0`, `protobuf==6.33.6`, `pillow==12.2.0` via `pip install --force-reinstall` AFTER all other pip layers. (`protobuf` 6.31.0 → 6.33.6 and `pillow` 12.1.0 → 12.2.0 were bumped in the v2.5.0 LeRobot v0.5.1 migration for v0.5.1's `grpcio-dep`.) The amd64 *base* `Dockerfile.amd64` has no floor block — CI pulls the published base instead of rebuilding it, and the thin overlay re-pins the floor on top of every base, so the student image always lands the pin. Verification command embedded in the layer prints the resolved versions at build time.
- **The `versions.env` plumbing is now complete** (the "0 writers" claim is stale). Writers: `docker-publish.yml::versions-env` (the "Emit versions.env artifact" job, `cat > out/versions.env` → uploaded as a workflow artifact) and `release-installer.yml` (the "Emit docker/versions.env for the installer payload" step, `cat > robotis_ai_setup/docker/versions.env`, baked into the `.exe` payload). Readers: `gui/app/constants.py` (`_read_image_tag_from_versions_env`, resolution order `EDUBOTICS_IMAGE_TAG` env → `versions.env` → `latest`), `installer/scripts/pull_images.ps1`, and `installer/scripts/verify_system.ps1`. The file is CI-generated, not committed, so it's absent in the source tree (readers fall back to `IMAGE_TAG=latest`) but present in released installers — so IMAGE_TAG-pinned rollback works for installed builds.
- ~~**arm64 LeRobot SHA pin** — `physical_ai_server/Dockerfile.arm64` carries a FIXME block~~. **SUPERSEDED 2026-05-28 (v2.5.0 LeRobot migration).** The arm64 (and amd64) SHA-pin verification machinery was removed when both Dockerfiles switched to `pip install lerobot[pi,smolvla,peft]==0.5.1` from PyPI — no more git submodule, no more `PHYSICAL_AI_TOOLS_REF` / `LEROBOT_EXPECTED_SHA` ARGs, no more `git rev-parse` runtime check. The 5-site SHA contract is gone; see Rule §5 (now a 3-site PyPI version contract). `talos_system_manager` is still SHA-pinned to `40981c6d...` on arm64 for build reproducibility of its `requirements.txt` (separate concern from LeRobot — the directory itself is still stripped by the amd64 thin-overlay).

### Cloud-API + Supabase — security/correctness fixes landed in `16b8378`

- ~~Jetson pairing-code race IDOR~~ → migration 022 + 2-step pair-intent flow (covered in "Critical architectural choices").
- ~~`register_dataset` IDOR (any student could register a peer's HF repo)~~ → trust-on-first-use HF author anchor in `routes/datasets.py`. KNOWN edge case (LOW): a student who deletes ALL their datasets can re-anchor on a peer's repo. ~~KNOWN race (MEDIUM): 2 concurrent first-time registers can each capture a different author~~ → FIXED by migration 026 `register_dataset_safe` (`ee6197f`): the whole register flow moved into a SECURITY DEFINER RPC serialised by `SELECT … FOR UPDATE` on the caller's users row; mismatch raises P0034 → 403. The LOW delete-all edge remains.
- ~~Modal cancel cost-bomb (start→cancel×10 → 10 GPUs running to timeout cap)~~ → migration 023 `cancel_requested` + `training_sweep.py` retry sweep (covered in "Critical architectural choices").
- ~~Service-role key leak via re-raised httpx/supabase exceptions in CI~~ → `main.py::_sanitize_probe_error` regex-strips Bearer/apikey before re-raise.
- ~~`/health` always 200, deploy gates verify the wrong pod~~ → `/health` returns commit+schema_ok, deploy gates assert commit equality.
- ~~Supabase 144 perf advisors + 3 actionable security~~ → migration 024 consolidates 32→11 policies, wraps every `auth.uid()` in `(SELECT auth.uid())` InitPlan subquery, drops 11 unused indexes; migration 025 hotfixes 3 FK-covering indexes that 024 over-eagerly dropped. Result: **144 perf → 7** (all 7 are `unused_index` INFO-level on freshly-created indexes, will "green up" once queries hit them). Security retentions: 2× `update_training_progress` (anon+authenticated EXECUTE — Modal worker uses anon key + worker_token row-lock; stronger than the proposed pre-check which would TOCTOU); 1× `workflow_versions WITH CHECK (true)` (trigger uses `app.user_id` GUC not `auth.uid()`; documented TODO for a future migration that adds a GUC-backed predicate) — **closed 2026-06-06 by migration 027** (GUC predicate live in production; rollback file in `supabase/rollback/`).

### What audits confirmed CLEAN

- LeRobot v0.5.1 installed via PyPI in both amd64 and arm64 base Dockerfiles. Build-time smoke tests in all 3 Dockerfiles (Dockerfile.amd64, Dockerfile.arm64, thin overlay) import every policy modeling module + `predict_action` + `make_pre_post_processors` and assert `CODEBASE_VERSION == 'v3.0'`. The old SHA `989f3d05ba47f872d75c587e76838e9cc574857a` is no longer pinned anywhere in the code; the 5-site contract has been superseded by the 3-site PyPI version contract (Rule §5).
- No pre-2026-05 safety guards leaked into images (grep for `joint_clamp|stale_camera|velocity_cap|nan_guard|safety_envelope` → 0 hits).
- No `.env` / credentials / tokens accidentally COPY'd into any image.
- physical-ai-server (v2.5.2+) ships its `physical_ai_server` package as a verbatim COPY of `physical_ai_tools/physical_ai_server/` (no overlays); the `image-source-parity` job asserts the image package is byte-identical to the repo, both arches. OMX overlays remain bit-identical across arches (sha256 verified inside images + by the parity gate).
- YOLOX-tiny ONNX present as exactly one copy per image with the correct sha256.
- OMX `apply_overlay` chain entries all covered — no orphan overlay files in `open_manipulator/overlays/` that don't reach the image. (physical-ai-server no longer uses an overlay chain — it is COPY-wholesale.)
- `.s6-keep` bind-mount truly load-bearing: `s6-rc.d/user/contents.d/` only has `s6-agent` enabled at image-build time; `physical_ai_server` service is defined but inactive without the runtime mount.

### Operator action items (cannot be done from CI)

- **Delete `REACT_APP_BUILD_ID` Railway service variable** on the `teacher-web` service. `railway.json` `buildArgs` should interpolate `$RAILWAY_GIT_COMMIT_SHA` correctly, but a residual frozen service variable was the 2026-05-19 root cause of the 5-day-stale teacher-web bundle. Belt-and-suspenders.
- **Enable Supabase leaked-password protection** in dashboard (closes 4th security advisor).
- ~~Resolve the arm64 LeRobot SHA pin FIXME in `Dockerfile.arm64`.~~ **DONE 2026-05.**

### What's deferred to next session

- Run `tools/docker-hub-cleanup.sh --execute` (cleans 5 junk repos + 12 `*-dirty` tags from April; 81 GB recovery from `robotis-ai-training` orphan)
- Run `tools/modal-cleanup.sh --execute` (the regex bug is already fixed — the script uses `--json` parsing and is runnable as-is)
- ~~Reconcile PyTorch cu121 vs cu128 drift~~ → Rule §5 was rewritten for v2.5.0: torch 2.7.x is now the single PyTorch version across all surfaces (Modal cu126 channel, student/Jetson cu128 channel inherited from Robotis base). DONE 2026-05-28 (LeRobot v0.5.1 migration).
- ~~Pin cross-arch package versions (safetensors, protobuf, pillow)~~ → both Dockerfiles pin to LCD via `--force-reinstall`. DONE 2026-05.
- ~~Decide on `versions.env` plumbing (add a writer OR drop the 3 readers as dead code)~~ → **DONE**: writers exist in `docker-publish.yml` + `release-installer.yml`; do NOT drop the readers (that would break installer tag-pinned rollback).
- ~~Tighten `workflow_versions` "Trigger inserts" INSERT policy via a GUC-backed predicate (S2 TODO in migration 024)~~ → DONE 2026-06-06, migration 027.
- ~~Harden `register_dataset` HF-author anchor against the concurrent-first-register race~~ → was ALREADY DONE by migration 026 (`ee6197f`); this entry had gone stale.


### 2026-09-04 — CLAUDE.md audit + 31 % compression, and the ~30 factual errors it found

`CLAUDE.md` was re-verified line by line against the code by six independent fact-checkers and then compressed from **236,514 → 171,488 characters (−27.5 %)**. The pass was aimed at 140 k; that target was not reachable without deleting rules, and the floor is recorded at the end of this entry. This entry records (a) the defects the audit found, and (b) the reasoning that was REMOVED from `CLAUDE.md` so it is not lost — the file's own rule is that the rule stays there and the dated story comes here.

#### A. Factual errors found and fixed in CLAUDE.md

Four were **self-contradictions** — the file asserted a thing in one section and its negation in another:

1. **`INFERENCE→inferable` in the capability map.** `StudentApp.js`'s nav array carries `capabilityKey` on exactly FOUR items (RECORD→recordable, TRAINING→trainable, EDIT_DATASET→editable, WORKSHOP→roboter_studio). `PageType.INFERENCE` has none, with an in-code comment saying so, and CLAUDE.md's own next sentence said "Inferenz is always visible". The `inferable` capability gates nothing in the nav.
2. **"the student compose publishes NO robot port at all".** `open_manipulator` publishes `127.0.0.1:5557:5557` (native camera ingest). Only `physical_ai_server` has zero publishes — and the file's own "Ports:" line listed 5557.
3. **"the Jetson compose forwards NONE of the six".** It forwards `EDUBOTICS_ROBOT_TYPE` (on `physical_ai_server`, defaulted `omx_follower`) and `EDUBOTICS_FOLLOWER_ONLY=1`; it forwards none of the five `EDUBOTICS_EDU6_*` knobs. The preceding clause ("Defaults: … Jetson `omx_follower`") is true only *because* that key is forwarded.
4. **`margin ≤ 256` on the edu6 commanded-tick clamp.** `_GOAL_EDGE_MARGIN_MAX_TICKS = 246`, and 256 is a RETIRED number the driver's own comment warns against re-quoting; the same CLAUDE.md sentence said "ceiling 246 INCLUSIVE" one clause earlier.

Stale claims:

5. **rosbridge URL.** Two places still said `ws://<hostname>:9090`. Since the 2026-08-06 rosbridge move `localRosbridgeUrl` returns same-origin `ws://<host>/rosbridge` on BOTH platforms, `setRosHost` no longer takes `piMode`, and a blocking test asserts the URL contains no `9090`.
6. **"There is NO token UI in React".** True only of the STUDENT surface; the Pi's `piOnly` `SystemPage.js` Schritt D posts to `/hf-token` deliberately, because a Pi has no tkinter GUI.
7. **`nginx.opi` `/video/` prefix.** It is `location = /video/stream`, an EXACT match, deliberately not a prefix — upstream `handle_stream_viewer` reflects the raw `topic`, i.e. reflected XSS on the Pi's own Origin, the very Origin the `/rosbridge` gate trusts.
8. **The object catalog is not fleet-fixed.** `_FIXED_CATALOG` (OMX, close −0.5) and `_FIXED_CATALOG_EDU6` (close 1.0) are selected by `fixed_catalog(profile_id)`. Note that `build_object_catalog_response()` calls the UN-parameterised `fixed_catalog()`, so the `GetObjectCatalog` wire response always carries the OMX variant.
9. **Contract-B "7 floats/pt"** contradicted the dual-width rule stated elsewhere: 7 on OMX, 8 on edu6.
10. **Both generators validate the robot-type id.** Only the Pi does (`resolve_robot_type`). Windows emits `robot_type` VERBATIM; its unknown-id behaviour is a fail-open `follower_only=False` derive — a both-arms `.env`, not a normalised profile.
11. **"the one thing the Pi RAISES on".** BOTH generators raise the byte-identical German `ValueError` on a contradictory `follower_only=False` for a leader-less profile.
12. **`IGNORED_STORAGE_KEYS` has FIVE entries**, not four — `edubotics_boot_scrub` was missing.
13. **`_TOOL_CLEAR_M` is 0.05 m** (module default, OMX), not 0.04; it has never been 0.04.
14. **`_set_follower_torque` has SIX call sites and six `_last_torque_reason()` sites**, not five (the "4 test doubles" figure was right).
15. **`register_dataset_safe`'s delete-all edge** is documented in this changelog, not in migration 026 (026 documents the concurrency race it fixed).
16. **`jlumbroso/free-disk-space`** runs on amd64 AND opi (`if: matrix.platform != 'arm64'`), not amd64-only.
17. **Only THREE of the four `ps_*` guards share `_ps_lex.py`**; `ps_temp_path_normalize_lint.py` does its own regex scan. (All four DO refuse a zero-file scan.)
18. **The documented `compileall` command omitted `robotis_ai_setup/pi_agent`** — CI has SEVEN roots.
19. **`supabase/_archive/` holds 20 `.sql` files** (19 numbered 002–021 with 014 absent, plus the unnumbered `migration.sql`), not "21 migrations". The archive's own README carries the same wrong count.
20. **`build-images.sh`'s Rule §3 belt re-checks only `safety_envelope.py`** in the staged tree; `training/trainers` and `evaluation` are guarded in the Dockerfile alone.
21. Smaller imprecisions corrected: `capabilities_json` carries 11 keys (OMX) / 15 (edu6) and the six named are the required BOOLEANS; the per-robot config YAML's selection key is NESTED (`physical_ai_server: → ros__parameters: → <robot_type>:`), not top-level; `operation_mode='collection'` is set inside `_init_robot_profile`, which is the LAST statement of `__init__`; the 5 web security headers are re-declared in every nested `location` **that sets any `add_header` of its own** (3 of 4); `identify_arm_via_docker` prefers STDOUT and reads the exit code only when stdout is EMPTY; the ROS-domain hash truncates to 2 bytes (`int.from_bytes(digest[:2],"big") % 233`); `entrypoint_omx.sh` compares `"${EDUBOTICS_ROBOT_TYPE:-omx_full}"` (1× `=`, 2× `!=`), never the bare variable; the white-screen guard has 5 grep sites, not 6; "both Dockerfiles / both nginx configs" is THREE of each; `_pick_synced_camera_msgs` lives in `communication/communicator.py`, not `data_manager.py`; the URDF asset directories are `public/omx-urdf/` and `public/edu6-urdf/`, not `<asset>-urdf`; the GUI Modus combobox offers all THREE profiles; `_prompt_finalize_install` has ONE consent exception (`reason="rootfs_mismatch"`); the Pi's mismatch constant is `_ARM_FAMILY_MISMATCH_DE` (leading underscore); the Pi's robot-type selector has a third disable condition (`savingRobotType`); the trajectory routes are FIVE in total including the by-name lookup; the sim reach ring is `reachAnnulus(caps)`, profile-driven (edu6 0.09/0.21), falling back to 0.10/0.28; `LeaderToggle` hides on one `!== true` plus TWO `=== false` clauses; the node runs ~33 services, not ~35.

Test counts were re-measured and are current: GUI 1288 (`OK (skipped=9)`), pi_agent 575, physical_ai_server 938 collected / 934 pass / 4 skip, cloud API 279, jetson_agent 30, React 57 files / 602 tests. `ci.yml` has 25 validator jobs; the overlay chain is 7 files; W4 publishes 8 images; 44 of 44 checkouts carry `persist-credentials: false`; the schema probe is exactly 13 tables / 7 column sets / 19 RPCs; `compose_env_parity.py`'s `INTENTIONAL` allowlist has exactly one entry.

Also noticed and worth clearing by hand: an untracked empty **directory** at `physical_ai_tools/physical_ai_server/.s6-keep` on the working tree — the Docker auto-create-as-directory failure mode the docs warn about, left over from a local run. It is untracked and at the wrong path, so CI is unaffected.

#### B. What was removed from CLAUDE.md, and why it is safe

The compression removed four categories, keeping the rule and deleting the surrounding prose:

- **Historical narrative** — what the code used to do and what the bug cost. The rule survives; the story is here or in an earlier entry.
- **Rejected alternatives** — "X was rejected because…", prototypes that fired zero times, the two candidate fixes for the `SensorPanel` banner. Where the rejection IS the rule ("do not do X"), the imperative was kept.
- **Test mechanics** — how a guard is built (AST walks, zero-file floors, what a mock declares, mutation notes). Test NAMES were kept, because those are what a future session must not break; the mechanics are readable in the test.
- **Measurements** whose number is not itself the rule — 588/600 home starts, 1500/1500 refused configs, the 29-origin nginx corpus, 40.5 % self-collision false-fire rate, the 37.8× over-zoom, 0/144 base-swing candidates, 167.9 mm below-table excursion, ~10.5 s auth timeout, 360 B/s idle publish cost.

Everything load-bearing was kept verbatim: every symbol and file citation, every constant and threshold, every German user-facing string, every "ask the user" trigger, every deliberate cross-platform divergence, and the whole of Rule §2 (hardware safety) and Rule §4 (ownership asserts).

#### C. Two code-side follow-ups the audit surfaced (not fixed here — this pass touched only docs)

1. **`workflow/object_catalog.py`'s own module docstring is stale in the same way `CLAUDE.md` was.** It still says the catalog is baked into the image "identical on **every machine and every** user", which stopped being true when `_FIXED_CATALOG_EDU6` and `fixed_catalog(profile_id)` landed. Worth a one-line fix so the code does not re-seed the doc error.
2. **An untracked empty DIRECTORY sits at `physical_ai_tools/physical_ai_server/.s6-keep`** on the working tree — precisely the "Docker auto-creates a missing mount target as a DIRECTORY" failure mode the docs warn about, left behind by a local run. It is untracked and at the wrong path (the real, tracked, 0-byte file is `robotis_ai_setup/docker/physical_ai_server/.s6-keep`), so CI and the image are unaffected, but it is worth deleting before it confuses someone.

#### D. Why the file stopped at 162 k and not 140 k

The compression was aimed at 140,000 characters. Four independent rewriting passes plus three compression agents all converged near 160 k, and the reason is measurable rather than stylistic: after the four archive-able categories are stripped, **re-wording yields 1-3 % per pass** — the first 48 k of the architecture section compressed by 2.4 % under a deliberate tightening pass, and the CI job list by 5 %. What remains is symbol citations, constants, thresholds, German strings and imperatives, i.e. one assertion per clause.

Two agent runs that *did* reach a 40 % cut were checked afterwards with a symbol diff and had removed load-bearing material: the compose bullet lost "don't remove the healthchecks", the `privileged` + `/dev:/dev` asymmetry and the `SYS_NICE`/`mem_limit` note; the elevation bullet lost the whole standard-token path including the `$`-free manual-command rule; the camera bullet lost "enumeration and capture MUST share the backend" and the republished topic names; and 144 identifiers vanished with the sentences that carried them. Those bullets were restored from the fuller draft, which is why the architecture section ended at 52 k rather than 43 k.

**The remaining ~22 k to reach 140 k is available only by deleting whole topics** — the calibration wizard's per-step mechanics, the editor-UI invariants, the CI job descriptions, or the command block's test-skip notes. Each is a real reference a session would otherwise have to reconstruct from the code, so the cut was stopped here and the number left honest. If that trade is wanted later, take it a topic at a time and record which topic went.

#### E. Second verification round — the compressed text, re-verified against the code

The first round verified the claims in the ORIGINAL file; the compressed rewrites were then checked only structurally (assertion greps, a symbol-loss diff, fence balance), which catches *dropped* facts but not *altered* ones. A second round therefore re-verified the SHIPPED text, three independent verifiers over three slices, each opening the cited code rather than judging plausibility. ~500 assertions checked in total.

**Result: zero factual errors in lines 1-321 and lines 477-677**, and one in the React slice. Every quantitative claim held — all six suite counts re-run live (1288 `OK (skipped=9)` / 575 / 30 / 279 / 938 collected / 57 files, 602 tests), 25 CI jobs, 44-of-44 `persist-credentials: false`, 10 secrets, 13/7/19 schema probe, 8 shellcheck paths, 7 compileall roots, 6 ACL-granting `.ps1`, storage keys 8/7/5.

**The one factual error, and it was inherited, not introduced.** The file said `useRosTopicSubscription` gates the adopt of `task_info.user_id` on `store.getState().auth.isAuthenticated`. It does not: `robotNamesMe` is an IDENTITY comparison — a non-empty `auth.hfUsername` that EQUALS `msg.task_info.user_id` — and `isAuthenticated` appears **zero** times in that file. The hook's own comment rejects the session reading by name: "is anybody signed in?" is no answer, because student B signing in while the node still holds A's `user_id` inherits it just the same. An engineer "restoring" the documented gate would have reopened the handover leak the identity comparison exists to close. The first round had confirmed that `robotNamesMe` gates both `user_id` and `private_mode` without ever checking what `robotNamesMe` *is* — a reminder that confirming a symbol's USE is not confirming its DEFINITION.

**Three editing defects of my own** were caught and fixed: two duplicated paragraphs (the arm-family fail-open rule appeared twice, the second copy missing two clauses; `write_hf_token is the sole writer` twice in one bullet) and a comma splice in Rule §3 — all three artifacts of splicing restored text back into compressed text.

**~30 over-cut rules were restored**, i.e. things the compression had removed that are constraints rather than history. The consequential ones: the `--workers 1` rationale (the Dockerfile's own comment points AT this file for it); the systemd repair's "never `restart`, never `enable`, never a unit not already installed" plus its fsync-the-directory durability step; `prune_superseded_tags()` being a NO-OP under an explicit pin; the two permanent DOF width rails; the degraded-boot ordering (`operation_mode` FIRST and OUTSIDE the try); "the old React robot-type picker is GONE and re-adding it is a regression"; `_shipped_compose_path()` being package-relative; `_LIFECYCLE_LOCK_WAIT_S` being DERIVED; the `/trainings/start` dedupe ordering; `predict()`'s per-tick camera re-check; the calibration sign-out gate's page clause; `Present_Load` being a FRACTION, not N·m; and `REACH_INNER_M/OUTER_M` being deliberately NOT the solver's wrist-centre span. An unverifiable "8e-17 m" figure (present nowhere in the repo) was replaced with what `tests/test_edu6_geometry.py` actually asserts: exact equality.

**Net effect on size**: restoring those rules moved the file from 162,283 to 171,488 chars. That is the honest floor — every character above 140 k is a rule, a symbol citation, or a constant that three independent verifiers judged load-bearing.
