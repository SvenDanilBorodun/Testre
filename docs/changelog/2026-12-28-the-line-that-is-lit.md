# The line that is lit is the one the arm is at (2026-12-28)

- **What a student saw.** Beside `robot.pin("Ablage", …)` and `robot.grasp("wuerfel")` in the next line the editor lit the pin for the eight seconds of the grasp, and the grasp never. The first whole lesson in Python found it (C4-12b), at its first run: it holds the lit line against what the claw does.
- **Why.** Ten lines a second go to the page and no more. A line that came sooner after the last one was thrown away, and a quick command is followed by the next at once. Nothing sent that line again: the program waits in the slow command. The old test held the throwing away.
- **Now** the newest line that came too soon goes out when the tenth of a second is over (`code_rpc.py::RunSession._emit_line`). A tight loop still lights ten a second. Behind the end, a stop or a failure nothing lights up: whoever ends the run takes the same lock.
- **Beside it: a program that is held said that it runs.** With „Pause“ the program stands at its next robot command, and that command told „running“ before it waited, by which the page takes a program for going on. It tells „paused“ now, and its line.
- **What was looked at and is sound:** blocks light up without a throttle, each one. A Java program does not say at which line it is, so nothing lights up there; the page promises „Starten und Stoppen“ for it.
