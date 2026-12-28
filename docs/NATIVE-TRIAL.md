# The trial: the real V1 learns a task

The sheet of the gate `TRIAL-PASSED` (spec C, C5-10). One person, one afternoon, a pen: record about 50 times, train once, let the
model run 30 times.

**The bar is the owner's judgement at this gate (`SPEC-DECISIONS.md`, Q-B4); this amends PLAN §5's "Pass bars" for this gate.** So
this sheet fixes what is written down and never what passes. It holds no number to reach.

It is for the owner alone. Nothing of it goes into the app or its pages.

| Part | About |
|---|---|
| 1 to 3: rule, equipment, table | 40 min |
| 4: 50 recordings | 45 min |
| 5: training, nothing to do meanwhile | 60 to 90 min |
| 6: 30 runs | 60 min |
| 7 to 9: what the app said, the judgement | 15 min |

It comes after the six bench sittings (`native/bench/sittings/`), with the app installed from its installer, not from a checkout.

## 1. The rule, before the first run

What counts as **one success**? Write it before any run and do not change it afterwards. It has to answer: where must the cube lie at the
end, must the claw have let go, how many seconds may it take, does a touch of your hand end it, does a cube that was pushed count.

One run is a success when: __________________________________________________

______________________________________________________________________________

Seconds allowed: ______   Written on (date, time): ____________________   Signed: ____________________

## 2. What is used

- Date: ________________________________________
- Arm and leader (serials): ________________________________________
- Version of the app (tab „System“, card „Aktualisierung“): ________________________________________
- Firmware of the board (the kit's record): ________________________________________
- PC (model, Windows edition), on mains or battery: ________________________________________
- Network (school, home, phone), cable or Wi-Fi: ________________________________________
- Tower camera: „Turm-Kamera“ on? Arm check of (date): ________________________________________
- Wrist camera: „Handgelenk-Kamera“ on?: ________________________________________
- How this version runs a model, filled in by the build session (steps in a plan, a new plan after how many, how two plans are joined):
  ________________________________________

## 3. The task and the table

**Put the cube into the bowl.** Cube 3 cm; bowl about 11 cm wide and 3 cm high.

**All distances are from one point: the axis the arm turns on, the middle of its base.** A ruler cannot reach it, so measure from the
front edge of the tower's base plate: that edge lies 5.4 cm in front of the point, and the middle of the edge is straight ahead of it.

Look at the table from behind the arm, the way it points. The bowl's middle is 20 cm in front of the point (14.6 cm from the edge) and
14 cm to the **right**. The cube lies on the **left**, where the tower's camera sees it past the arm. Mark 25 places there with small dots
(pencil, or tiny stickers where pencil does not hold): 5 rows away from the arm, 5 dots in each.

| cm from the point (from the edge) | 19 cm left | 15.5 cm | 12 cm | 8.5 cm | 5 cm left |
|---|---|---|---|---|---|
| **25** (19.6) | 21 | 22 | 23 | 24 | 25 |
| **22.5** (17.1) | 16 | 17 | 18 | 19 | 20 |
| **20** (14.6) | 11 | 12 | 13 | 14 | 15 |
| **17.5** (12.1) | 6 | 7 | 8 | 9 | 10 |
| **15** (9.6) | 1 | 2 | 3 | 4 | 5 |

**Ten places that are never recorded**, each in the middle of four dots. Do not mark them, or the camera learns them too:

| A | B | C | D | E | F | G | H | K | L |
|---|---|---|---|---|---|---|---|---|---|
| 1-2-6-7 | 3-4-8-9 | 4-5-9-10 | 7-8-12-13 | 9-10-14-15 | 11-12-16-17 | 13-14-18-19 | 16-17-21-22 | 17-18-22-23 | 19-20-24-25 |

Did you take another task, cube, bowl or area? Say so here: _________________________________________

**The scene mat of the kit lies on the table: yes / no.** (The simulated table had it. The same for the recordings and the runs.) Draw a
line round the bowl, so that you see when it has moved.

**The light.** Lamps on (which): ______________________   Window: daylight / blinds down   Sun on the table: yes / no

Take one photo of the whole table from the front, with the lamps on as they are. Nothing else lies where the cameras look: the recordings
are public on Hugging Face, because the training reads no private ones.

## 4. Recording

Name of the dataset: ______________________________   Who led the arm: ____________________

In the „Aufnahme“ tab: task text ______________________________   Seconds for one recording ______   Pictures per second ______

Turn the cube a little differently each time, by about as much as a minute hand goes in two or three minutes. How far did you turn it?
hardly / a little / any way round. A recording that went wrong: „Wiederholen“, and one more stroke in the table. The arm is
yours to lead as you like; only write down how you did it.

- **Where the arm stands when a recording begins:** always the same place (take a photo of it: this is the **start pose**) / wherever the
  last one ended
- **How the hand begins:** it moves as soon as the recording runs / it waits a moment first / now this, now that

| Recordings | Cube on the dots | Done again (strokes) | Light: same as in 3? | Arm began at the start pose? | Hand: at once / waits / mixed | What the app said, what went wrong |
|---|---|---|---|---|---|---|
| 1 to 10 | 1 to 10 | | | | | |
| 11 to 20 | 11 to 20 | | | | | |
| 21 to 30 | 21 to 25, 1 to 5 | | | | | |
| 31 to 40 | 6 to 15 | | | | | |
| 41 to 50 | 16 to 25 | | | | | |

Episodes asked for on the page (it begins with 5): ______   Recordings in the dataset at the end (tab „Daten“): ______   On Hugging Face („Aktuell“): yes / no

The dataset itself knows to the frame how long each recording is, how long the hand waited, where the arm stood, how far it came behind
the hand, and how bright the pictures are. The build session reads that from it.

**Before you press „Stoppen“ in the tab „System“, close the app or pull its cable, here and at the end of the day: lead the arm down onto
the table with the leader.** None of these makes it limp. The board holds it up for about five minutes more (300 s) and then it falls, with
nobody near. Is it still up? A hand under the forearm, the 12 V off, and lay it down; as long as the 12 V are on it is stiff and cannot be
laid down by hand. (This paragraph goes once the app lays the arm down by itself.)

## 5. Training

- Name of the model: ________________________________________
- „Schritte“: left empty (automatic)? The number the app shows: ________________________________________
- Training hours booked, and used: ________________________________________
- Started at, finished at: ________________________________________
- Id of the training (the build session looks it up): ________________________________________
- What the app said, if anything: ________________________________________

## 6. 30 runs

**The arm moves by itself as soon as the model is ready.** Nobody within its reach, a hand at the 12 V switch. „Stoppen“ ends a run. Lay
the cube down only while no run is going, from the side: no hand under the arm.

Film all runs from one spot, from the side, so that the claw and the cube are seen, and say the number of the run aloud: the app keeps no
pictures of a run. Same light as in 3; if not, note it at the run. Watch the line „Heute noch … Min. Cloud-Zeit“.

The runs are in this order so that a change of the light or the line meets both kinds of places. Runs 1 to 20 begin from the start pose of
the recordings. Runs 21 to 30 are started **where the last run ended: nobody leads the arm back by hand**, just press „In der Cloud
starten“ again. If the app drives the arm to the start pose by itself, these ten test that drive; write under „Note“ when it did not
get there.

How does the arm get to the start pose before runs 1 to 20? The app drives it there / I lead it there with the leader / ________________
(No start pose in part 4, because the recordings began anywhere? Choose one now and take a photo of it.)

**Since the last recording, was anything moved or pushed?** The bowl yes / no · the arm or its plate yes / no · a camera yes / no · the mat
yes / no. What: ______________________________

- **Time:** the clock when you press start; by it the build session finds the run in the app's logs.
- **Turned:** the cube as in the recordings (**r**) or otherwise (**o**).
- **Answer:** the „Antwortzeit“ on the page in the middle of the run, in ms.
- **End:** **1** in the bowl · **2** taken and lost on the way · **3** went down and missed · **4** never went down, hovered ·
  **5** did not move · **6** the app ended the run (its sentence into part 7).
- **Missed where** (only for 3; seen along the claw's way to the cube): **S** short of it · **P** past it · **L** left · **R** right.
- **Table:** a cross when the claw touched the table.
- **OK:** yes or no, by your rule in part 1 and by nothing else.

| Run | Time | Cube at | Turned | Arm began at | Answer, ms | End 1–6 | Missed where | Table | Seconds | OK | Note |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | | dot 1 | | start pose | | | | | | | |
| 2 | | A | | start pose | | | | | | | |
| 3 | | dot 19 | | start pose | | | | | | | |
| 4 | | L | | start pose | | | | | | | |
| 5 | | dot 8 | | start pose | | | | | | | |
| 6 | | F | | start pose | | | | | | | |
| 7 | | dot 25 | | start pose | | | | | | | |
| 8 | | C | | start pose | | | | | | | |
| 9 | | dot 12 | | start pose | | | | | | | |
| 10 | | G | | start pose | | | | | | | |
| 11 | | dot 4 | | start pose | | | | | | | |
| 12 | | H | | start pose | | | | | | | |
| 13 | | dot 15 | | start pose | | | | | | | |
| 14 | | B | | start pose | | | | | | | |
| 15 | | dot 22 | | start pose | | | | | | | |
| 16 | | E | | start pose | | | | | | | |
| 17 | | dot 10 | | start pose | | | | | | | |
| 18 | | K | | start pose | | | | | | | |
| 19 | | dot 16 | | start pose | | | | | | | |
| 20 | | D | | start pose | | | | | | | |
| 21 | | dot 7 | | nobody led it | | | | | | | |
| 22 | | dot 24 | | nobody led it | | | | | | | |
| 23 | | dot 13 | | nobody led it | | | | | | | |
| 24 | | dot 2 | | nobody led it | | | | | | | |
| 25 | | dot 20 | | nobody led it | | | | | | | |
| 26 | | dot 9 | | nobody led it | | | | | | | |
| 27 | | dot 17 | | nobody led it | | | | | | | |
| 28 | | dot 5 | | nobody led it | | | | | | | |
| 29 | | dot 21 | | nobody led it | | | | | | | |
| 30 | | dot 14 | | nobody led it | | | | | | | |

A run that you stopped for another reason (a phone, a person in the way) does not count: strike it out, say why, do it again.

**After the last run, before you close the app or press „Stoppen“ in the tab „System“: lead the arm down onto the table with the leader.**
Otherwise the board holds it up for about five minutes and then it falls.

| Count | OK | of |
|---|---|---|
| Places that were recorded, from the start pose (1, 3, 5 … 19) | | |
| Places that were never recorded, from the start pose (2, 4, 6 … 20) | | |
| Nobody led the arm back by hand (21 to 30) | | |

**Only if there is time:** five runs with the cube 3 cm outside the area, and five where you move the cube 6 cm once the arm is on its way
(from the side, with a stick, never with the hand). On an extra sheet, the same columns.

## 7. Every refusal and every stop, in the app's own words

Copy the German sentence as it stands there, also when it did no harm.

| When (time; recording or run) | The sentence | What you did, did it help? |
|---|---|---|
| | | |
| | | |
| | | |
| | | |
| | | |
| | | |

## 8. How closely the arm follows the hand

The one comparison that has an earlier measurement. It is made on the bench and not here: the OMX's in `native/bench/README.md`, section
13 (OMX-LAG), the V1's in sitting 5, step „lag“. Here only what your hand felt while recording: ________________________________

## 9. The judgement

**Passed / not passed** (strike one out)   Date: ____________________   Signed: ____________________

Reasons, in your words:

______________________________________________________________________________

______________________________________________________________________________

______________________________________________________________________________

## Afterwards

To the build session: photos of these pages, the film, the photos of the table and of the start pose, the names of the dataset and the
model, and the folder `%LOCALAPPDATA%\EduBoticsStation\logs`. It types the table of part 6 into the trial's record as it stands, wrong
runs included.

What the simulated trial of 27 December 2026 left open for a real arm, and which part answers it:

| Open question | Answered by |
|---|---|
| Does it work with a real claw, real forces, a real hand? | 6, the film |
| Places that were never shown | 6: even runs against odd ones |
| An arm that nobody led back by hand | 6: runs 21 to 30 |
| Where does the claw end when it misses? | 6: „Missed where“, „Table“ |
| How long the answers take on a real line, and whether that matters | 6: „Answer“ beside „End“ |
| Light, noise and blur of real cameras | 3, 4, the dataset |
| A hand that waits before it moves, one that starts at once | 4, the dataset |
| Whether the automatic number of steps is enough on the cloud's GPU | 5, 6 |
