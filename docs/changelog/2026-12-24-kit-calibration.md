# 2026-12-24 — Which stored calibration a start of the native app takes (spec C, C4-11, first half)

One arm, one tower and up to thirty Windows accounts at one school PC. The arm check that lies in an account's folder is what
the arm model reckons with and what the tower guard rests on, so a start has to take the newest one any account measured.

**The spec's order was a file's last-write time**, with a refusal of one more than 300 s ahead. Three things speak against it.
With the clock behind, a student measures, everything says „ok“, and the next start takes last month's calibration again. With
the clock ahead and corrected later, every good calibration of that day is „from the future“ and is moved aside. And the
store itself rewrites `arm_check.json` whenever its target flag changes, so an old one gets today's date. The robot has one
holder at a time, so there is a fact that needs no clock: what an account had seen when it measured. Each account keeps that
list in its own folder. A counter or a last holder in `kit.json` was rejected, since every account may write there; a number
per folder too, since the largest number leaves no next one and a forger would write it. The 300 s rule is gone.

**The spec's list of gates was older than the code** (`PP_MAX_PX`, `ASPECT_TOL` and `K_MAX` went with the real lens in
2.41.14) and shorter than it had to be: every gate of `arm_check.judge` can be computed again from a stored record, and all but
the worst single tag of `camera_only.run`, also the lens against the tower, which the spec held to be live only. So the product's
own `gate_readings` is asked, and no list is kept here.

**Two markers became one file.** `seen.json` says what was seen, what the last start took and whose it is. The spec's
`arm_check.adopted.json` and `camera_only.adopted.json` would have had to change together with the list: more states for a power
switch to leave behind.

**What else was found on the way.** A file that an app wrote with administrator rights belongs to the group Administrators, and
C4-08a's check would have let nobody read it, its own account included. A reset asked for `arm_check.json` alone, although a
skip acts for the whole kit. A stale record of one's own would have been moved aside and the page would have said that the robot
was never measured. The station may load neither numpy nor the server package, so the „same `select`“ the spec wanted there judges
by the contract's hash alone until a tier ran.

**A finished arm check could be lost on Windows at the moment it is written.** The store replaced its files with a bare
`os.replace`, the node reads the same files once a second for its state, and Windows refuses to replace a file that anybody has
open. The first guess, a sharing mode for the reader, was measured and does not help; even a handle that only asks for a file's
attributes is in the way. So reads and replaces of `autocal/store.py` take turns, and the threads of the arm check and of the
lens step wait up to a minute for another program. That minute made an old untruth large: „Abbrechen“ answered that nothing had
been saved while the file was about to land; it refuses now. And a session that ends in that minute leaves the arm check whole
beside its place, so such a file counts as measured and the next start finishes it. The robot's public key had the same fault:
the station reads its file for every page of another device, a refused write left the old key there until the next start, and
such a page then handed over no token at all.

**What the checks caught in this package itself.** The two-account probe's junction never took place (Python's `CreateJunction`
asks for the process's token, which a thread acting as a standard user is refused): the row after it had proven nothing, and
Windows' refusal looked like a wall. Twelve random years passed and two hundred did not: our copy, standing in for an original
that cannot be read, claimed more than its start knew. A full disk made a good record count as unfit.

**What an independent check found, and what it changed.** The order held against some 13 900 random starts; three things around it
did not. A good calibration of one's own was opened a second time to be judged, and when a scanner had it for those 20 ms it was
called old and an older one of another account came into force for good. Judging now needs no file: the bytes the look has read
go through the store's own verdict. The same class sat in the store, where a held file read as „none“ and would have set the arm
model back to the nominal arm until the next write. „Sie ist die neueste für diesen Roboter“ was said of older ones, and once of
none: the sentence came from the choice, not from what the folder held afterwards. And a step that had told the student that it
had failed came into force at the next start, for the whole kit, when a scanner kept its file from being deleted: such a file has
a note beside it now. Also from the check: the arm check holds the calibration mode until its result is in force, the tower has a
bound against the plate, and „Arme verbinden“ waits five seconds for the page's look and not forty.

**Two more of the same kind came up in the repair.** Our copy, standing in for an original that cannot be read, was judged by
what its account had seen last; four hundred random years with starts that see nothing took that apart several times, until each
list said only what it can know. And what has no answer now stays in force instead of giving way to a date.

**The newest or none.** The check's second look found what the first repair had brought: „what cannot be done now changes nothing“
kept a REPLACED arm check in force while the disk was full, and the tower guard 14.5 mm where the owner had signed 29.0. The
conductor turned the rule round: once this PC knows of a newer calibration nothing older counts, also when the newest is damaged.
Then the question what „knows“ means did most of the work. A file with rubbish in it may not cost a class its lesson, and a new arm
check has to end the state whatever lies in another folder, with any date. So the lists now keep the date and the folder of every
record they saw, and a damaged file is known again by them. Random years with files that rot, some twice, found one wrong turn
after the other on the way there, among them a circle of three that beat each other, a copy that rotted and passed for a measurement, and a
damaged file whose only trace was an account that had long moved on.

**Two that were older.** A file that cannot be opened for another reason than being held (no handle left, a bad block) still read as
„none“ in the store, and the arm model stayed nominal under a guard for a calibrated arm. And last month's `arm_check.json`, put
back alone into a fresh folder, beat every newer one: a list that is missing was taken for one that could not be written.

**Measured** (macOS, native 3.13.18): a start with 300 accounts that each measured takes 0.3 s for the choice. Whether the mat
check notices another robot, simulated over 24 V1 kits: with another whole kit (arm, plate, tower, mat, camera) it refused 489 of
552 pairs and passed 63; another arm alone on the same plate it cannot see at all, and the joint offsets of two arms differ by
1.1° in the median and up to 2.7°.
