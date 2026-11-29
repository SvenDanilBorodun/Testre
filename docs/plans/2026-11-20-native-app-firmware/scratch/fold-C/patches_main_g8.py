import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')
old_start = "| OQ-1 | With kit state per PC (R8) every account of a PC can write `arm_check.json`."
i = d.t.index(old_start)
j = d.t.index("\n", i)
new_row = ("| OQ-1 | With kit state per PC (R8) every account of a PC can write `arm_check.json`, and the arm model and the tower guard read it. "
"`admit_arm_check` (C4-11) refuses a file outside the arm check's own parameter bounds (joint offsets ≤ 3°, axis tilts ≤ 1.5°, the mount, the droop envelope, finite numbers; `store.read` adds the contract hash, the profile and the image size), and the mat check at every start compares the stored camera and tower pose with the live tags. "
"What remains: a hand-edited file INSIDE those bounds is indistinguishable from a real arm check of a badly assembled arm, and it can put the believed arm several centimetres from the real one (one joint offset of 3° is about 18 mm at the V1's 0.34 m reach; three offsets together more). The tower guard's calibrated residual (13.0 mm on the V1) assumes a truthful arm check and does not cover that. Before R8 a student could only spoil their own account's calibration; now it is the next student's too, silently. Is the folded default enough? | "
"(a) the folded default: re-gate at every robot-tier start, and the System page's kit line names when the stored arm check was made (`created_utc`); "
"(b) only an elevated task writes the arm check (a standard user cannot edit the file; needs an installer-registered task and decides who may calibrate — a classroom-process change); "
"(c) the arm check stays per ACCOUNT (each account calibrates once per kit; contradicts R8 for this one file); "
"(d) one calibration folder per account inside the kit root (`…\\kit\\calib\\<sid>\\`, writable only by its creator through the folder's ACL), the kit uses the newest admitted arm check of ANY account and the kit line names whose it is from the file's NTFS owner — no elevation, nobody can alter another account's file, a forged one carries its author's name; it does not stop a student from writing a forged file of their own | "
"(a); my recommendation for the first school with shared accounts is (d) | "
"it is the tower guard's input (Rule §2 surface) on a shared PC; (b) and (c) change who calibrates and how often, (d) changes the kit folder's layout and its installer ACL |")
d.t = d.t[:i] + new_row + d.t[j:]
d.save()
