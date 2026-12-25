# 2026-12-25 — a PC that stands still is no camera that is silent

- **How it was found.** `test_a_camera_that_begins_slowly_is_waited_for` was red once in 22 runs on Windows. The question was whether a standstill of the machine does that. It does not: a standstill makes a read late, and late helps there. A wait of the simulated camera that ends a moment *early* does it, and none can any more. But the same standstill, put into a lesson that runs, closed the tower.
- **What happened.** The real capture process, stopped as a whole while it streams: after 1.8 s both cameras go on at once. After 2.2 s the webcam does, and the tower was closed, waited for 2 s, was opened again and proven anew: 3.7 s more without a picture when an open takes 1 s, 7.7 s when it takes 5. The webcam is judged when a read has failed. The tower's verifier asked the clock first, also with a good picture in its hand.
- **Now** a picture in the hand is no silence, and without one the silence is believed at the timer's second look, since the timer may wake before the reader. A tower that is truly silent is said to be after 2.75 s instead of 2.25. When only the reader stands, that is what a silent camera looks like, and it is still one.
- **What lay behind it, for both cameras.** The PC nearly always stops while the reader waits inside a read. What the driver took then lay ready afterwards and got the time of now: pictures 2 to 9 s old beside an arm of now. The rule of C4-10 threw three away after a pause *between* two reads, and saw none of this. A picture is judged by its own time now, which OpenCV hands over with each one: it went on since the last picture, but by half a second less than ours. Whether a real camera's time is good for it is bench B16's; one that says nothing changes nothing.
- **A bound of 0.3 s for throwing them away was wrong**, in the first form of this repair: a PC is busy after it stood still, and with 0.1 s for each picture an old one came through. It is a number of pictures now.
- **Its own time may jitter.** Any step back counted as a clock that begins anew, so with 33 ms of jitter one standstill in nine let an old picture through (the checker). Only a step back of more than half a second does now, and a clock that says the very same twice.
- **The first twenty pictures of the tower** have three seconds. A standstill among them was „zu dunkel“, and where „Turm-Kamera“ is ticked there is no second try: the tower's profile went off. One pause of a second or more moves the time on by itself. **Once**: a camera with one picture in 1.2 s pauses each time, and became a tower when every pause counted.
- **A test that was red in every fresh environment, and only there**: the simulated camera loads OpenCV in its first read, for five seconds, so its first picture was old before there was one to hold it against. That is so in the product as well when the PC stops inside a camera's very first read; no take runs then. The test looks at what comes after the first standstill.
- **What it is worth in a recording**, run with the V1's real robot tier, arm link and recorder:

| Stands still in the second take | before | now |
|---|---|---|
| everything, 0.8 s | the take is recorded again, all three are kept | the same |
| the cameras alone, 1.2 s | the same | the same |
| the cameras alone, 2.2 and 4 s | the session ends: „sendet keine Bilder mehr“, the first take is kept | the same: two seconds without a picture are the recorder's own bound |
| everything, 2.2 and 4 s | the session ends and blames the scene camera, which is being opened again | the session ends, since the board has stopped the arm after a second: it blames the leader arm, and the cameras go on |

  So it saves no recording of the V1. It keeps the camera for what comes next, and for all that is no recording.
- **A tower that becomes slow is no silent slide show.** One picture in 2.5 s keeps the tower open now. The recorder ends the session at the first pause of 2 s; at 0.7 a second it records the take again and says why; the page names the rate from 27 a second down.
