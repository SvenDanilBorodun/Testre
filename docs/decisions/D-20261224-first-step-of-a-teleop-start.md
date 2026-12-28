---
id: D-20261224-first-step-of-a-teleop-start
date: 2026-12-24
status: accepted
decided-by: owner
title: A start of the teleoperation is cancelled when the leader is suddenly more than 0.30 rad away
supersedes:
superseded-by:
amends:
amended-by:
---

# A start of the teleoperation is cancelled when the leader is suddenly more than 0.30 rad away

## Context
V1, native app only. The start compares the leader with the follower (bound 0.30 rad); between that and the first setpoint lie the board's answer and one reading, about 20 ms. When the arm link stands still just then and somebody turns the leader, the first setpoint is where the leader is afterwards. Forced with real processes, the leader turned by 0.8 rad: 57 of 60 and, in the check, 39 of 40 starts followed with that step; by simulation the arm is there within 0.24 to 0.6 s. Never seen in use. Today's OMX has the same gap at a start, and a collision stop; the V1's firmware has neither the collision stop nor the tracking watchdog yet. It is a new stop of the arm, so it was the owner's to decide (Rule §2). The question as it was put: „if the leader arm suddenly moves more than 17 degrees right at the start of leader control, A: cancel the start (my recommendation), or B: let the arm follow?“

## Options
- A: the arm does not move, the student reads a message and starts again.
- B: the arm follows with the step, as it is.

## Decision
Owner, 2026-12-24: „i choose A.“

## Consequences
- The first setpoint after a start is held to the start's own bound. The start looks three times: before the board is asked, before the first setpoint and before the second one. Beyond the bound it is refused as not in step, and the student never hears that the arm follows. Refused at the first two looks, nothing is sent to the arm. Refused at the third, the arm has the first setpoint already, which was within the bound, and has moved by at most those 0.30 rad.
- An arm that already follows is not touched: a far goal after a stand-still is executed as it is (SPEC-DECISIONS MD6, from Q10). Its floor, the collision stop and the tracking watchdog, is not in the firmware yet: a condition before a release with teleoperation goes to schools.
- **Clarified 2026-12-27 (conductor, C5-02): of the claw the bound compares where it is told to be, of the five arm joints where they stand.** The bound is there so that no first setpoint jumps. An object between the fingers holds the claw off its goal, which is what squeezes the object: a leader whose claw is where that goal is asks for nothing new, and a setpoint there moves nothing. By the claw's reading every start with something 0.30 rad wide in the claw was refused, and the student was told to hold a leader still that stood still; and a leader opened as wide as the object would have been in step, 0.55 rad from what the claw was told. All three looks go by it (`link.py::follows_from`), as the way to the leader does (`readings.begins_at`). The bound is the owner's 0.30 rad as before. What holds one of the five off its goal is in the arm's way, and the arm would come down on it: they go on being compared by where they stand.
- Reopened by: a school or the bench sees a start cancelled although nobody turned the leader.
