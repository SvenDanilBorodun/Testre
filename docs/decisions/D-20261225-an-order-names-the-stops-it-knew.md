---
id: D-20261225-an-order-names-the-stops-it-knew
date: 2026-12-25
status: accepted
decided-by: conductor
title: An order names the stops its sender knew of, and one from before a stop is not done
supersedes:
superseded-by:
amends:
amended-by:
---

# An order names the stops its sender knew of, and one from before a stop is not done

## Context
Decided under `D-20261224-the-conductor-decides`; native app only, no school has it yet. The PC reads the arm, judges and then asks. What happens between the two only the board sees. On the soft board (package B11, 2026-12-25) the clear of a first STOP opened a second one and a motion followed; a torque-on from before the STOP key stiffened a limp arm; a goal from before a bus fault ran once the fault had healed itself; a torque-on from before a restart of the board was taken.

## Options
- A window of time: a STOP wins for one second after a press. The PC may stand still for longer; an order came up to 6 s after its press.
- Only the clearing of a latch names the stop it was seen from. A torque-on needs no cleared latch, a bus fault clears itself, and a restart beside a limp arm leaves no latch.
- The board counts its stops, and whoever gives power or motion or clears a latch names the count he had read.

## Decision
The third. One u32, `stops`, in every STATE: the start's random `boot_id`, plus one for every latch that is set, also one that is set already. ENERGISE, TRAJ, MODE teleoperation or setpoint and CLEAR_LATCH carry it; another number than the board's own means that nothing is done and `stopped_since` is answered. What stops the arm is asked for nothing.

The student reads: „Der Arm hat inzwischen angehalten oder ist neu gestartet. Bitte auf der Startseite „Roboter aktivieren“ drücken.“

## Consequences
- The arm link's patience for an answer (1 s since 2026-12-27, `T_LINK`) rests on it: a copy that arrives late is refused when the arm has stopped meanwhile.
- No rule for a restart, another board on the cable, a second press or a late order is needed beside it, now or for a guard that comes later (B15, B16): whoever sets a latch through `kernel.c::latch` is covered.
- The wire changes (STATE, ENERGISE, TRAJ, MODE, CLEAR_LATCH, the engine's pipe); it is not frozen before B18.
- A healthy lesson never hears the answer: only a latch or a restart moves the number. Shown by random lessons on the soft board and over the real arm link, with a PC that stands still for up to 0.9 s.
- Reopened by: an ordinary lesson in which the answer appears although nobody stopped the arm.
