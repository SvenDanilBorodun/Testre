---
id: D-20261225-the-board-looks-itself
date: 2026-12-25
status: accepted
decided-by: conductor
title: The board looks at a limp arm itself when it was out of its hands, and never switches a stiff one off
supersedes:
superseded-by:
amends:
amended-by:
---

# The board looks at a limp arm itself when it was out of its hands, and never switches a stiff one off

## Context
Decided under `D-20261224-the-conductor-decides`; native app only, no school has it yet. The board reads who the servos are and where the joints stand when it starts. Behind that: a servo swapped while the board had power from the USB cable got torque with a factory window; joint 2, turned 5 degrees past the end of its map between the bridge's look and the torque-on, was driven back by 175 degrees; and after another program had switched the servos on, or an „off“ got lost with its answer, STATE said 0 beside a stiff arm, whose reader takes hold of it.

## Options
- Leave it to the PC, which asks before its request and cannot see what happens behind it.
- The board looks before every torque-on: refused by the owner for the one after hand guiding (`D-20261224-no-look-after-hand-guiding`).
- The board looks where a start would, and only when the arm was out of its hands.
- For a stiff arm it finds: switch it off (it falls, nobody holds it), or take it over as at a start.

## Decision
- A limp arm whose bus was silent for a second, whose servos lost their power or that somebody else has had is probed as at a start, once a second until all is well.
- The first torque-on of an arm that was found limp or lost its power by itself is refused (`band`) when a joint stands more than `BOOT_POSITION_TOLERANCE_TICKS` outside its window, in the torque-on's own read. Never after the student's own „off“.
- STATE's `torque_mask` has a 0 only for a servo that was read as off. A stiff arm the board finds is taken over (it holds, `restart_hold`) and never switched off by it for that.

## Consequences
- Nothing on the servo bus comes later in any cycle of an arm that holds or moves; a look takes 0.13 s beside a limp one.
- A limp arm whose cable was out for a second needs up to 1.3 s more until „aktivieren“ is possible.
- The five minutes after which an arm nobody uses is switched off stay as they are, for a found one too.
- Reopened by: the bench, if an ordinary limp arm is probed again and again.
