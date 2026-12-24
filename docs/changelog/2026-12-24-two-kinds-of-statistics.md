# 2026-12-24 — two LeRobots, two kinds of statistics

A dataset with ten takes or more from a student's robot (LeRobot 0.5.1), recorded on in the native app (0.6.1), could not be edited any more: a deletion, a split and a merge ended in „ein unerwarteter Fehler“, and so did the repair of an old one whose first table was torn. Nothing was lost.

- **Why.** Both write a table row for each take with the statistics of its columns. For a column of whole numbers 0.5.1 wrote the least and the greatest as whole numbers, 0.6.1 as decimals. An edit writes the rows ten at a time into one table; the first ten gave the column its kind, and the first row of the other kind ended the edit. With fewer than ten old takes both kinds were in the first ten, and became decimals.
- **Found** by the fourth check of the recording repair, whose generator of old schools' datasets ran on both LeRobots: 21 repairs failed on 0.6.1 only.
- **Now** the engine reads every statistic but the count as a decimal, whoever wrote it. The test counts the fleet's own fixture on to six sessions, records on with the recorder of today, and deletes, splits, merges and repairs.
