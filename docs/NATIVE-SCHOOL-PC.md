# A school PC: the record sheet

The one sheet of the gate `SCHOOL-PC` (spec C, C4-13). GitHub's Windows machines have no school's scanner, no policies, no cameras, no arm
and no second pupil; this sheet holds what only a real school PC shows. **One copy per PC**, filled in with a pen, in this order, as an
**ordinary user** of the school and with its protection software switched on. A sentence of the app is copied in German, word for word. A row
has a bar only where it names one.

**Time:** about half a day per PC. The spike kit runs 60 to 100 minutes and then once more on battery, the heartbeat lesson 45 minutes.
**Bring:** the V1 with its leader and both power supplies, the tower with its camera; the spike kit on a USB stick, with the plain servo
adapter and a second USB cable for the board; the login of a pupil; a second Windows account on the PC. **Somebody from the IT** is there
for part A and for that account.

PC (a number, no name of a person): __________   Model, year: ____________________   Memory: ______ GB   Disk: SSD / HDD   Date: __________

## A. Before anything is installed

> **For the school's IT.** Die Testversion von „EduBotics V1“ ist noch nicht signiert. „Smart App Control“ muss auf dem PC **ausgeschaltet** sein;
> auch mit dem Auswertungsmodus geht es nicht. Wird es später eingeschaltet, startet EduBotics nicht mehr, bis es eine signierte Version
> gibt. Sperrt der PC Programme mit AppLocker, geht nur das Installationspaket für alle Benutzer.

| What | Where to look | Write down |
|---|---|---|
| Windows edition and version; an „N“ edition? | Einstellungen → System → Info | ________________________ |
| Smart App Control: off / evaluation / on | Windows-Sicherheit → App- & Browsersteuerung | ________________________ |
| AppLocker, WDAC or another block on programs | ask the IT | ________________________ |
| Protection software, its version, live protection on | Windows-Sicherheit → Viren- & Bedrohungsschutz | ________________________ |
| Kind of account: local, the school's domain, Entra; does its folder roam or lie on a server? | ask the IT; `echo %LOCALAPPDATA%` | ________________________ |
| WebView2 Runtime and its version | Installierte Apps | ________________________ |
| Microsoft Visual C++ Redistributable installed? (one PC should have none) | Installierte Apps | ________________________ |
| The earlier EduBotics installed? Version | Installierte Apps | ________________________ |
| Is the PC reset at each logoff (a „frozen“ PC)? | ask the IT | ________________________ |

## B. Install and first start

One PC gets the installer for one account, another one the installer for all users. A PC without the Visual C++ files has to be among them.

| What | Do | Write down |
|---|---|---|
| Download | `EduBotics_Setup_User.exe` or `EduBotics_Setup_Machine.exe`, about 300 MB, over the school's line | minutes ______; what the browser, SmartScreen or the scanner said |
| **Install for one account** | as an ordinary user, scanner on, stopwatch from the first click | seconds until no file names run any more ______, until the end ______ (GitHub: 60 to 100, and 75 to 127); the last sentence |
| **Install for all users** | the IT, stopwatch | seconds ______ / ______; the last sentence; does a pupil's account find the icon? |
| What it says of this PC | start menu, „EduBotics V1 prüfen“ (for all users only), else `EduBotics.exe --selftest` | the text, kept with this sheet |
| A PC without the Visual C++ files | both rows above | installs and starts / the sentence |
| An update while the app is open | install once more while the window is open | the open window stays: yes / no; seconds ______; the next start is the new one; free room before and after ______ GB |
| An installation that is cut off | cancel it in the middle, once | the old version still starts: yes / no |
| Remove it | „Installierte Apps“ → „EduBotics V1“ | the question about the recordings came at the removal: yes / no; after „Nein“ the recordings are still there; for all users: the last box names the folders that stay |
| A PC that forgets its accounts at each logoff | log off, log in, click | seconds until the page ______; what was missing that the pupil had before |

| What | Do | Write down |
|---|---|---|
| The first start with the scanner on | click „EduBotics V1“, stopwatch | seconds until the window ______, until the page ______; every sentence that came |
| The second start | close it, start again | seconds: ______ / ______ |
| A block by Windows or the protection software | | which program, which message, its number |
| The network through the school's filter | tab „System“, „Netzwerk prüfen“ | each line, green or red, with its hint; does the school open encrypted connections? |
| Login and a saved program | log in, open Roboter Studio | works / the sentence |
| **The earlier product beside it** (C7-05) | tab „System“ on a PC that has it, and on one that never had it | the card there / not there; its first sentence; the two names under „Installierte Apps“ with their versions; after „Verstanden“ and a restart gone; in a second Windows account there again |

## C. The window

**Before each logoff, shutdown, closed lid or „Stoppen“ here: the arm lies on the table.** None of these makes it limp. The board holds it up
for about five minutes more, and then it falls.

| What | Do | Write down |
|---|---|---|
| Minimised for a minute | environment running, a camera picture on the page; minimise, wait, restore | seconds until the pictures run again (8 are allowed) ______; does the „Protokoll“ show that the reader paused? |
| Clicking the icon a second time | | the same window comes to the front: yes / no |
| Logoff and shutdown **while a recording runs** | twice each | what Windows showed; next start: seconds ______; is the recording there and playable? |
| The lid closed for five minutes, during a recording and while „Stoppen“ ends | | what the app said, what the arm did |
| Alt+F4 with the cursor in a text field, the mouse's back button, Ctrl and the wheel | | anything that should not happen |
| Two screens of different size, high contrast | | readable / what not |

## D. Arm and cameras

Cameras have a runbook of their own: [`native/bench/CAMERAS.md`](../native/bench/CAMERAS.md). Here only whether they passed: B2 ______  B4 ______  B6 ______  B7 ______

| What | Do | Write down |
|---|---|---|
| „Umgebung starten“, the first time after the PC was switched on | stopwatch | seconds until „läuft“ ______; the second time ______ |
| The tower's camera on this PC's Windows | „Turm-Kamera“ on | the line „Turm-Kamera-Prüfung: …“; on an „N“ edition the sentence about the missing part |
| How punctual the PC is: window minimised, once on mains, once **on battery** | the spike kit, [`native/spikes/windows/schoolpc/`](../native/spikes/windows/schoolpc/README.md), both runs | the two zip files, kept with this sheet |
| **The heartbeat over a lesson** | 45 minutes: 15 recording with the leader, 15 a block program that moves, 10 with the window minimised, 5 on battery; a browser with a video beside it | the bar, **written by the owner before the run**: at most ______ stops and ______ warnings |
| – what came of it | `%LOCALAPPDATA%\EduBoticsStation\logs\robot-tier.log`; count only the lines with „the arm reports …“: one stop can write its word into a second line | `link_lost` ____ `teleop_lost` ____ `setpoint_lost` ____, each with what the arm was doing (`link_lost` stops it only while it moves); lines „no heartbeat for … s“ ______, the longest ______ s |

## E. Datasets under the school's scanner

| What | Do | Write down |
|---|---|---|
| Record | 5 short takes, then look at each in „Daten“ | all playable: yes / no; sentences |
| **Change a dataset while it is scanned** | delete an episode, split, merge the parts; ten times, at least once during a full scan of the user's folder | „Eine Datei des Datensatzes wird gerade von einem anderen Programm benutzt …“: how often ______, did a second try help? The longest change ______ s; all takes still playable at the end |
| What stays behind | restart the app, look into `%LOCALAPPDATA%\EduBoticsStation\datasets` | folders that belong to no dataset ______ |
| Upload over the school's line | one dataset | minutes ______, megabytes ______; then search `…\EduBoticsStation\hf\xet` for „hf_“: found / not found |

## F. The pupils' own programs

| What | Do | Write down |
|---|---|---|
| Python and Java, and their wall | start menu, „EduBotics V1 prüfen“, with the app closed | the line „Python- und Java-Programme“ |
| One Python and one Java program | an example of each | run / the sentence |
| What a program can do to the screen | `sandbox_at_the_screen.py`, by the build session's word (its first lines say how) | the file `sandbox-am-bildschirm.txt`, kept with this sheet |

## G. Two pupils, one robot (only where the app is installed for everyone)

| What | Do | Write down |
|---|---|---|
| The second account while the first one's environment runs | „Benutzer wechseln“, start the app | the sentence that names the first account |
| Whose arm check counts | arm check in account 1, „Umgebung starten“ in account 2 | the line in the arms' card |
| Can account 2 change account 1's folder? | Explorer: `%ProgramData%\EduBoticsStation\kit\calib`, try to delete | refused / not |

## Result

Everything above that was not as it should be: ________________________________________________________________

______________________________________________________________________________

Filled in by: ____________________   Date: ____________________
