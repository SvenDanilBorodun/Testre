# 2026-12-25 — A calibration belongs to one arm (C4-11a, native app)

**Why.** An arm check belongs to one arm, one tower and one camera, and its record lies on the PC. Nobody asked whether the arm at
the cable was the one it was measured with. The mat check looks at the mat, the tower and the camera: simulated over exchanged V1
kits it passes 11 to 15 % of them, and another arm on the same plate it cannot see at all. The owner decided on 2026-12-24 that the
native app notices it (`docs/decisions/D-20261224-notice-another-arm.md`).

**What it is.** The V1's board says a number of its own at the start of each session. Every arm check and skip carries it; the
store compares for everybody who reads. With another arm the real one starts no Roboter Studio program, the tower guard keeps the
29.0 mm signed for an arm nobody measured, and the student reads why. Each arm at a PC has its own newest calibration, and gets it
back without a new check when it is plugged in again.

**What came up on the way.**
- The number comes a moment AFTER the robot tier has begun. The first version chose without it at nearly every start, took the
  newest of all, and then said that another arm was connected: a class with two arms would have started its environment twice each
  time. Only the whole station with two boards on one cable showed it. The start now waits up to ten seconds for the board.
- An arm check of the second arm would have written over the first one's file, and a skip would have taken it out of reach. It gets
  a name of its own now, which every start reads.
- An answer can be older than it looks: a question that was on its way while the cable was moved is answered by the old board. That
  held for what the board had found on its servos as well, and was so before this change.
- It is the number of the board and not of the arm: a board that is replaced costs one arm check. The owner knew that when deciding.

**The fourth look of the check (same day).** Three things were untrue or late. With two arms in turn the page called a calibration gone that
was not: what this account had in force last was the other arm's, and it was compared with this one's (3 to 5 % of the starts with three arms
in turn; the package's own random lessons had allowed the word „older“ where nothing was ever deleted). An arm that came back after the other
one had been measured read that the disk needs room; now every calibration of another arm that is loaded means „stop and start again“, in a
sentence that is also true for an arm that comes back. And a second exchange within five seconds of the first left the other arm's numbers in
force until those five seconds were over: each start of a board is asked for its number at once.
