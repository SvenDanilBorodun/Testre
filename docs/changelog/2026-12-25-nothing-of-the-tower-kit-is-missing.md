# 2026-12-25 — nothing of the camera tower's kit is missing in the native app (C4-11b)

**What.** `native/tests/test_tower_kit_inventory.py` holds the 25 rows of the tower kit (spec C, Appendix 2) as facts, and
`test_tower_kit_e2e.py` runs the kit's first lesson on the real robot tier: no calibration and the reason, a whole arm check of twenty
poses, „in Ordnung“, a program that moves the arm, a covered camera, another arm, another camera. Four things C4-11a had left are done:
a used-up lens does not come back from memory, Roboter Studio says why it asks for an arm check, a finished arm check that waits for its
file says so, and a lesson with a second arm at the PC no longer makes the list forget which calibration of the first was the newest.

**Why a table of names was not enough.** The spec asked for a fence over the names on the wire with the expression
`^/(edubotics/(scene_camera|tower|home_glide|calibration)|studio|calibration)/`. Run over today's sources it finds 4 of 15 names and none
of the eight under `/edubotics`: `/edubotics/tower_state` has no slash after `tower`. A green fence that sees a quarter of what it guards is
worse than none. The names now come from the wire inventory's manifest and from the sources, by the words of the kit.

**How „live“ is known.** The tier's process notes every function that begins (`sys.monitoring`, one call per function), so a row is green
because the driver's tower check, the guard, the planner RAN in a lesson. That found its own first error: the lesson pressed
`/edubotics/home_arm` for „Grundstellung“, which is the driver's own way home; the planner's rung that keeps off the tower had only run
for the page's hint. The page's button is `/workshop/jog` with `mode: home`.

**Tried with faults of the app, not only of the table.** With one line of the code changed inside the running app, eight times exactly its row
turned red (a contract without its zone, a trim nobody hands on, another fall of the arm, another verdict on the way home, a stamp that is
not written, a merge that asks no camera, a tag too many, a black live picture); a camera without a state and a wrong statement take the
rows along that a student would lose too. The checker planted 22 more: a row says that a thing RUNS, the tests it names say that it does
the right thing, and no fault passed both.

**The pictures are drawn.** `autocal_sim`'s kit is drawn as the tower's camera sees it, the target on the gripper where the arm stands
at that moment, and goes through the camera ingest to the real detector (at most 0.33 px off where the corners are). So a whole arm
check runs in the native app without a kit. One test has the product's own capture process open that camera and send to the tier: nowhere
else do the two meet. What a real arm's sag and a real lens do stays the bench's.

**A list has a word for each arm.** The random lessons with three arms, rotting files and deleted folders found two faults of the first
version: JSON is written with sorted keys, so „the last sixteen arms“ were the sixteen highest numbers, and a start with another arm put
a ruin of this one away.

**Not built: a sound copy that counts for everybody.** Tried in its simple form: an account wrote its own numbers and a list that calls
them Anna's newest, and every account worked with them under Anna's name.
