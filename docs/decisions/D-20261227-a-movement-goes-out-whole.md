---
id: D-20261227-a-movement-goes-out-whole
date: 2026-12-27
status: accepted
decided-by: conductor
title: In the native app a movement goes to the arm as one message, and „Stopp“ is a request to the arm
supersedes:
superseded-by:
amends: D-20261225-an-interrupted-motion-is-over
amended-by:
---

# In the native app a movement goes to the arm as one message, and „Stopp“ is a request to the arm

## Context
The node cut every movement into pieces of a second and sent the next one when the last had ended, so the board had nothing in hand at any
join. On the soft board, one pause of 0.6 s in a movement of 10 s ended 16 of 60 movements and stood 11 more still; on GitHub's slow Windows 11
28 of 35 lessons were red. ros2_control, Universal Robots' client and Klipper all keep the controller supplied ahead of time. And „Stopp“ sent
the arm nothing: it finished its piece, up to a second. SPEC-C C6-01b (owner N4, 2026-12-11) had asked for both; the conductor put it first on
2026-12-27, together with „Stopp“ waiting for no answer.

## Options
- The whole movement in one message; the arm link feeds the board ahead of time already (512 points, 17 s).
- Pieces sent ahead of time: a new request in the pipe's protocol, and still a sender that has to be on time.
- Pieces and a more patient arm link: no movement ends, and 81 of 240 stand still visibly.

## Decision
The whole movement in one message (up to 200 s; a longer one in parts of that). „Stopp“, a press of „Roboter aktivieren“ and the end of the
environment ask the board to brake along the path, at once and without waiting for the answer to the movement, and again until the arm
stands: a movement that was on its way may reach it behind the first request. „Stopp“ is over when the arm stands.

## Consequences
- A pause of the PC, or of its line to the board, that is shorter than the board's own second costs a movement nothing: it was not interrupted, so
  it is not over. What `D-20261225-an-interrupted-motion-is-over` calls an interruption stays one: a cable that was out, a lost piece, a
  latch, a second without a heartbeat.
- The board has up to 17 s of a path in hand. So an interrupted motion is stopped by a standing rule (`Rail.watch`) and no longer by one attempt.
- The images, the simulator and today's product are unchanged: a publisher has to be entered (`trajectory_builder.takes_whole_movements`).
- Reopened by: a real arm on which braking along the path takes longer than a student expects of „Stopp“ (0.12 s from 0.9 rad/s, 0.4 s from the
  quickest movement, by the board's own constant).
