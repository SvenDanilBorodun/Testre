---
id: D-20261225-an-interrupted-motion-is-over
date: 2026-12-25
status: accepted
decided-by: conductor
title: A motion of the native app that was interrupted is over, and the next activation does not wake it
supersedes:
superseded-by:
amends:
amended-by: D-20261227-a-movement-goes-out-whole
---

# A motion of the native app that was interrupted is over, and the next activation does not wake it

## Context
The node sends a motion in pieces of about a second, each planned from the end of the one before, and nobody told it what became of a piece. A playback at 0.3 rad/s, the cable out for 0.3 s: the arm stood still for three seconds, then the next piece moved it, with a jump of up to 23 degrees in one cycle; nobody had pressed anything, and the card said „failed“ all the while. The same after a servo bus that was silent for a moment, and when „Roboter aktivieren“ was pressed during a playback: the two took the arm from each other, and the card said „aktiv“. A jog that lost half its way answered „Bewegung ausgeführt.“ It carries out the owner's „Link loss in a program: Stop and hold“ (PLAN §2.4). Decided by the conductor under `D-20261224-the-conductor-decides`.

## Options
- The motion is over: the arm holds, and nothing the node sends moves it until a new „Roboter aktivieren“ has gone through.
- The motion goes on from where the arm stands: it would start by itself, seconds later, with a hand near it.
- A check that every piece begins where the last one stands: it needs a number, and a new guard. Its place is the board (B11), as the last line of defence.
- For the press during a motion: refuse the press, or let it win.

## Decision
The motion is over, whatever interrupted it: the cable, a piece that did not arrive, a silent servo bus, a restarted board, a second without a heartbeat, the STOP key, a collision, somebody else at the torque. A program ends as failed also when it stood between two motions, for it plans the next one from where it believes the arm to be. The student reads one sentence: what happened, and what to press. No motion ends as done whose pieces did not all arrive.

„Roboter aktivieren“ wins: it first ends whatever the node is sending, waits for that with a bound or says why not, and then the arm goes home. The card says „aktiv“ only when the arm is there and nothing else has moved it.

## Consequences
- `Rail` hands a piece over in the thread that sent it and is shut from an interruption to the next activation; `Motions` ends the node's motions by the node's own flags; `WorkflowManager.fail` is new in the server package, and nothing in today's product calls it.
- After any fault that makes the card say „failed“ a jog, a playback, a program and a cloud run wait for the next activation, also when nothing moved at that moment. Guiding the arm by hand, holding it again and taking a position work meanwhile.
- A second without a heartbeat ends a program that was only waiting. A PC that stands still while nothing moves the arm costs nobody an activation.
- A servo that is silent for less than the board's second is not covered yet: the board goes on along the path, and the servo jumps to it. Decided with it: the board ends a motion when a servo has not answered for 0.3 s, and that is an interruption like every other. B11 builds it; the number, and how often it stops a sound arm, are the bench's.
- Today's product is unchanged: it has the same gap between the pieces and their sender.
- Reopened by: a lesson in which a motion ends that nothing had interrupted.
