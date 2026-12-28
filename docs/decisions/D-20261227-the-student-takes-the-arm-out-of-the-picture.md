---
id: D-20261227-the-student-takes-the-arm-out-of-the-picture
date: 2026-12-27
status: accepted
decided-by: owner
title: The student takes the arm out of the camera's picture with a command, the robot never does it by itself
supersedes:
superseded-by:
amends: D-20261227-studio-repairs-before-the-tower-kits
amended-by:
---

# The student takes the arm out of the camera's picture with a command, the robot never does it by itself

## Context
At the Grundstellung the arm stands before 18 % (V1) and 23 % (OMX) of the printed zone. A cube there is not in the tower camera's picture, and „Greife“ asked for a cube that lay there.

The first repair let the robot take the arm away by itself when a look showed nothing. In the usual endless program („wiederhole fortlaufend: Grundstellung; falls sehe ich Würfel: Greife, ablegen“) with no cube left the arm then swung for ever: „Grundstellung“ brought it into the picture, the question took it out, every 5.7 s, over the place where the student lays the next cube.

## Options
- The robot leaves the picture by itself, with a rule that keeps an idle program still (remember what each picture hid).
- A command of its own that the student puts into the program.

## Decision
Owner: „Don't make it automatic. I want it to be able to implement as a function in Blocky, Python and Java. So it's something the students can build into the program."

## Consequences
- The block „Arm aus dem Bild fahren“, `robot.clear_view()` in Python and `Robot.clearView()` in Java drive to the observation pose, planned and judged like „Grundstellung“, the claw as it is.
- No question („sehe ich“, „Anzahl“, „finde“, „warte bis sichtbar“) and no „Greife“ moves the arm for a look. „Solange sichtbar“ and the second try after a failed grasp keep their own way out of the picture, as in 2.41.16.
- While the arm stands in the picture, the line of a waiting „Greife“ says that it may hide the object and names the command.
- The command goes to the schools with 2.41.17. It is the exception to „no new command in 2.41.17“ in `D-20261227-studio-repairs-before-the-tower-kits`.
- A page older than 2.41.17 does not know the block: it shows a program only up to it. The program in the cloud stays whole until somebody saves there, and then the version list keeps it.
