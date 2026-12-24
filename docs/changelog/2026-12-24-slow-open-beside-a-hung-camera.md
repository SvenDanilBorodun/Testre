# 2026-12-24 — between the end of an open and the first picture

- **What was seen.** `test_an_open_that_takes_its_time_is_no_crash` was red once on GitHub, on a branch that does not touch the cameras: the capture process would have ended itself beside a camera that had just opened. Not a slow runner: an instant in which the rule was wrong.
- **The rule had a gap.** A call that hangs in a driver ends the process, unless another camera works or is being opened. „Is being opened“ ended with the open; „works“ began with the first good picture. In between was neither. With the simulated camera that is 30 ms, and a look a second met it now and then. A real one is started by its first read, and of the tower's camera the first twenty pictures are only looked at.
- **What it did in a lesson.** The real process with a tower that opens in 7 s and gives its first picture 1.5 s later, beside a wrist whose call hangs: it ended after 9.1 s, with no picture, and the next one, and the one after that. With an open of 40 s a lesson would have had no camera at all, and one sick camera would have been the cause.
- **The class.** An age or a flag that covers a part of the way was taken for the whole of it. Three more places had the same fault: one read that stalled for more than 5 s, and a camera that was opened anew after a silence, ended the process too; „liefert Bilder, aber sie kommen nicht beim Roboter an“ counted from the lesson's start and stood on the page for a moment when a camera had opened after more than 5 s; and „streams“ was said before the time of its picture was set.
- **The first repair counted failed tries and went too far the other way** (the checker). One good picture, or a plug that was out for a moment, set the count to nothing, so a camera that gives one picture for each open, or none at all behind a loose plug, counted for ever and the hung one never came back in that lesson. A count has to be told what makes a try a failed one, and there is always one more way.
- **The rule now goes by the time, not by failed tries.** Works is pictures that flow: 5 s of them without a pause that the camera's own reader would call a silence. A camera counts while they have flowed in the last 30 s, and a try begun in that time is waited for to its end, so that no slow open is given up. Nothing else begins the time anew.
- **The first two tries of a lesson are waited for whatever they take, and the pause between them** (`bridge.TRIES`). An open of 12 s and two reads of 10 s use up the 30 s, and a camera that works at its second open only then gave no picture, in every process anew; `main` had waited for it. The two mistakes are not alike: one try too many ends by itself, one too few comes back for the whole lesson. The count goes up when a try begins, and no picture, plug or refused open sets it back. So there is an end to it whatever the camera does: two tries, or the time and one try.
- **Two mistakes of its first form, found by a row of the checker's table that nobody had meant to change.** The time ran from the lesson's start: with a list of Windows that takes 35 s it was over before any camera could be tried, in every process anew. It begins with the first try. And the word was stored and renewed at each open, so it outlived its time by the pause between two tries (up to 10 s for the tower's camera): it is worked out when it is asked for.
- **The same number for the other sentence.** „Kommen nicht beim Roboter an“ took each pause of a second for a new beginning, and with a pause every three seconds a robot that got nothing for 40 s was not said. It is the reader's silence, 3 s, there as well. What a real slow camera does was never measured (a webcam that exposes for longer in a dark room is expected to give some five pictures a second, not one in three); so it is no number of ours but the one by which its reader gives a camera up since 2.41.10. Bench B19 writes down the real one.
- **What it costs**, with the real bounds and a wrist that hangs from second 3 on (it counts as hung after 30 s), in seconds until the process ends itself:

| The other camera | before | first repair | now |
|---|---|---|---|
| silent from the start | 34 | 42 | 42 |
| the tower's, silent | 34 | 44 | 44 |
| sends damaged pictures only, is held by another program, or is a tower without 1080p | 34 | 34 | 34 |
| worked, dies at second 45 | 51 | 78 | 77 |
| the same, and opens in 8 s | 51 | 85 | 85 |
| opens in 40 s, then silent | 41 | 122 | 122 |
| works at its second open only, which takes 12 s | not ended | not ended | not ended |
| one good picture for each open; none and a loose plug | 35 | never | 34 to 41 |
| any, and Windows' list of cameras hangs too | 60 | 60 | 60 |
| opens in 45 s and works | 46, in every process anew | not ended | not ended |

  One run each; they repeat to about a second. What is more than „before“ is the price of the last row: nobody can tell a camera that will work after its open from one that will not. The 122 s are two tries, each an open of 40 s and two reads of 10 s in which Media Foundation waits for a picture; one try alone would be 61 s, at the price of the row below it. In most rows no camera works at all, and the page says what helps at once.
- **What is assumed**: that no camera needs a third try in every process. Beside a camera that hangs it gets one only if it begins in the first 30 s.
- **Each of these has a test that forces the moment**: a slow first read, a picture that takes two seconds to make, a thread that stands still, two threads that come at once (one silence of the tower was counted twice, by its reader and by the timer of its state, in the first form of this repair). None waits for it to happen.
