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

**Measured** (macOS, native 3.13.18): a start with 300 accounts that each measured takes 0.3 s for the choice. Whether the mat
check notices another robot, simulated over 24 V1 kits: with another whole kit (arm, plate, tower, mat, camera) it refused 489 of
552 pairs and passed 63; another arm alone on the same plate it cannot see at all, and the joint offsets of two arms differ by
1.1° in the median and up to 2.7°.
