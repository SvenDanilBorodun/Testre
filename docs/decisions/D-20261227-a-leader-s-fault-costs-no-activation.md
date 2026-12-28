---
id: D-20261227-a-leader-s-fault-costs-no-activation
date: 2026-12-27
status: accepted
decided-by: conductor
title: A leader that cannot lead leaves the robot active without it
supersedes:
superseded-by:
amends:
amended-by:
---

# A leader that cannot lead leaves the robot active without it

## Context
Decided under `D-20261224-the-conductor-decides`; V1, native app only, no school has it yet. „Roboter aktivieren“ takes the arm home and then slowly to where the leader stands (spec C, C5-02). The package's text ends the activation as failed, with spec B's sentence, when a servo of the leader is not limp or not set up. The arm stood at home then, sound and under power, and the student had no robot: „Servo 13 … Bitte EduBotics kontaktieren.“, and nothing said that it works with the leader switched off in Roboter Studio, or its plug out. A leader whose cable comes out during a lesson already costs no activation.

## Options
- As the text has it: failed, and the way out is the switch or the plug.
- Active without the leader; the card names what is wrong with it.

## Decision
Active without it, with one true sentence that names the leader and says that everything else works: the rule of the cable that comes out.

## Consequences
- It holds for every end of the way to the leader that is the leader's: broken, held too low or beside the camera tower, moved on and on, not reached. The card is yellow, says why, that what works without the leader works, and that „Leader verbinden“ in Roboter Studio goes on.
- What is the arm's stays an activation that failed: no reading, no power, a latch of the board. The arm is looked at for that, not the code of the answer (`activation.py::Activation._stands`). „Stopp“ on the way ends the activation as before.
- The wish for the leader stands: the next activation tries it again. „Leader verbinden“ on a robot that has to be activated first is a wish too, and the activation fulfils it (`Teleop.enable`).
- Reopened by: a school in which a student does not see that the leader does not lead.
