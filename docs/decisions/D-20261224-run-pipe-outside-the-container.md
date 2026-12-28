---
id: D-20261224-run-pipe-outside-the-container
date: 2026-12-24
status: accepted
decided-by: conductor
title: The pipe between a student program and the robot lies outside the container's folder
supersedes:
superseded-by:
amends:
amended-by: D-20261228-nothing-is-tried-before-a-program
---

# The pipe between a student program and the robot lies outside the container's folder

## Context
On Windows a student's program reaches the robot over a named pipe the robot side makes for each run (spec C, C6-02). It lay in the folder Windows keeps for the sandbox's container, `\\.\pipe\LOCAL\`, because Microsoft writes on the page of `CreateNamedPipe` that pipes of a container „must use“ that syntax. Two faults followed. Windows drops the folder with the container's last program and every pipe in it, so a program that started right after another one found no robot (10 of 16, design review, run 51470047706). A token held by the broker kept the folder alive, and then one program could shut it against everybody: Python and Java started no more on that account until „Umgebung starten“ (run 51482940508).

## Options
- Keep the folder alive and guard it: put its access lists back before every program, through handles opened before the first one ran. It works on the stand-in, but it is code for something nobody needs kept.
- Keep the folder alive and let go of it after a program that shut it: the robot side makes the next pipe the moment it hears of the end, so there is always a moment in which a pipe lies in a folder that is about to go.
- Give the pipe a name outside, `\\.\pipe\edubotics-rpc-<32 hex>`, with the access list it had. Microsoft's sentence speaks of a pipe a container MAKES; ours is made outside and only opened inside. The design review's own probe opened such a name from inside in 36 of 36 looks, also where the pipe in the folder was lost, and Chromium's Crashpad has worked this way for years.

## Decision
The conductor's, on the independent checker's proposal: the name outside, and nothing of the container is held by the broker any more. It takes back one line of the design review of the same day („names below `LOCAL\`“ must not change). It is not the owner's own answer.

## Consequences
Every program finds the container's folders new. Any process of the PC can list the names of pipes, wherever they lie, so the name guards nothing. What each can do with it:
- **Before the run:** the name is 128 random bits and does not exist yet; the first instance is made with `FILE_FLAG_FIRST_PIPE_INSTANCE`, so a name somebody took fails the start.
- **Another account, its programs and its container of the same name:** the list names the user as well as the package; Windows asks a contained program for both.
- **Another container of the same account (a browser, a Store app):** the list names one package, and the transport refuses to be handed anything but one container's SID.
- **The network:** the pipe takes no remote client.
- **What is left of the last student's program:** it carries the same user and the same package, so it could open the pipe; the run's token is the gate, one that greets without it is let go, and the run's job has ended every process before the next one starts.
- **The program itself:** it may open the pipe and make no instance of it (`0x12019b`), so it cannot play the robot.
- **When all instances end at once,** the name is free for a moment. The listener joins no pipe that is another account's; a program that connects in that moment would speak to a stranger, who hears its robot calls and its run's token, which opens nothing for him, because the real pipe's list refuses him. Inside the folder only the user's own processes could take the name in that moment, outside any account of the PC can; it takes a second person logged on and all five connections of the program ending together.
- **After the run** the name is gone, and nobody opens it again.

If a later Windows refuses a container a pipe outside, the broker's self-test finds it at every start and switches the languages off with a sentence. That test, `native/tests/test_sandbox_next_program.py::test_nothing_a_program_shuts_stays_shut_for_the_next` and `test_programs_that_follow_each_other_at_once_all_reach_the_robot` reopen the question.
