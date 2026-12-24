# 2026-12-24 — two windows of the tower camera, and a dataset that was repaired

The rule that never lets the tower camera's old and new window into one dataset and the repair of lost recordings were built on two branches and met here for the first time. Both read the same small file in the dataset, the stamp.

- **What held.** After a deletion, a split, a merge, „Beide behalten“ and „Reparieren“, and after a session of today's recorder (LeRobot 0.6.1) on a dataset of the fleet, the stamp still names the old window, and a robot with the new one is refused before anything is written, in the images' layout and in generations.
- **What did not.** Releases before 2.41.14 removed a backup under its own name. When such a removal had lost only the stamp, the backup still counted as whole, because no table names the stamp. Undoing the split then put back a dataset of the tower without its stamp: refused to its own robot, and open to every robot without a tower. A backup now also has to hold every `.json` of `meta/` that the dataset made from it holds.
- **A stamp that cannot be read just now** was an error for every reader already. Each of them now has a test in which the stamp is silent exactly once: silent from then on, the next reader had covered for a missing check, and three planted faults that no test saw showed it.
