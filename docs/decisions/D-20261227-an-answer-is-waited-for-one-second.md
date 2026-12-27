---
id: D-20261227-an-answer-is-waited-for-one-second
date: 2026-12-27
status: accepted
decided-by: conductor
title: The arm link waits for the board's answer as long as the board waits for the arm link, one second
supersedes:
superseded-by:
amends:
amended-by:
---

# The arm link waits for the board's answer as long as the board waits for the arm link, one second

## Context
Decided under `D-20261224-the-conductor-decides`; native app only, no school has it yet. A command that was not answered went out again after 100 and 200 ms, and at 300 ms the arm link gave up the session. The board itself stops the arm only when it has heard nothing for 1 s (`T_LINK`). Since an interrupted motion is over (`D-20261225-an-interrupted-motion-is-over`), an ordinary program or the arm check ended with an answer that was merely late: on the soft board 47 of 180 movements of 10 s with one pause of the answers of 0.4 to 0.8 s; on GitHub's emulated, slow Windows most lessons.

## Options
- As it was: 0.3 s.
- 1 s, asked again every 100 ms: ten copies of a movement that arrive at once when a line that stood still moves again.
- 1 s, ever more rarely: at 0, 0.1, 0.3 and 0.7 s, as Klipper does it.

## Decision
The third, for every command that only touches the board's memory, stops included: a stop is not given up sooner than a movement. The flash commands keep their own numbers.

## Consequences
- The same `cmd_id` each time: the board's memory counts ids, not time, so a copy is answered and never done twice. What overtakes stays: a STOP, a torque-off and MODE HOLD fence everything older, a newer movement supersedes the older one, and `stops` refuses what is from before a stop of the board's own.
- What a student sees: the arm holds for up to a second and then begins where it stands. After a full second the movement is over, with today's sentence.
- A torque-on may land 0.7 s after the look instead of 0.2 s; the board holds its own reading of that moment against the band.
- „Stopp“ on the page sends the arm nothing yet: a piece that is still unanswered can begin up to 0.7 s after the press. Whoever sends a whole movement in one message (C6-01b) sends a MODE HOLD for that press.
- The arm bridge waits for a new reading as long (`torque.READING_S`, 1.2 s instead of 0.5 s): an activation, a jog and a program in a stand-still of 0.55 to 0.9 s were refused with „keine Gelenkdaten“ or „bitte die Umgebung neu starten“, 12 of 12 times, and go through now. A limp arm that has to be looked at before the node's own torque-on is still refused after 0.5 s: the node waits 3.0 s for its torque service, and the request alone may take 2.0.
- Reopened by: a school PC whose answers come later than a second in an ordinary lesson.
