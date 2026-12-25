# 2026-12-25 — A slow school line is not a dead one

A dataset could never be loaded over a slow line, and a longer video never went up. Found by the check of C5-08's third round (T1); as old as the download worker, in the students' release as well.

**The way down.** `huggingface_hub` writes a file in pieces of 10 MB and loads eight files at once. The supervisor of the download saw only the disk and ended the worker after 120 s without growth. At 2 Mbit/s, sixteen videos of 4 MB: 30.4 MB had come, 0.2 MB were counted, „kommt nicht mehr voran. Prüfe die Internetverbindung“, everything removed, the next try the same. A Start that has to load a newer online version was refused for the same reason.

Two ways were judged on the product's own service, worker and client behind a line of a real speed:

| Line | The library's piece made small (256 KB) | The bytes that came are counted | As built: both, 64 KB, and what is below |
|---|---|---|---|
| 2 Mbit/s | loads (the check's run) | loads | loads, 281 s for 64 MB |
| a classroom of 15 behind 1 Mbit/s | „stalled“ after 177 s: eight pieces together need 250 s | loads | loads |
| the same over TLS | „not reachable“ after 150 s with both: a TLS record needs longer than the ten seconds the library waits | | loads |
| 2 Mbit/s, every connection cut after 30 s, videos of 12 MB | — | „not reachable“ after 189 s: 46 MB came, no piece was ever whole | loads, 529 s for 96 MB |
| 2/15 Mbit/s, cut after 60 s | „not reachable“ after 371 s, with the count as well | — | loads, 420 s for 4 MB |
| 2 Mbit/s, every connection reset after 45 s | before: the first reset is the end (93 s) | | loads, 293 s: 2 MB more than the dataset |
| 2 Mbit/s, the line gone for 20 s | before: „not reachable“ at once, all lost | | loads after 40 s as well, for 14 MB more |
| dead: connections open, no byte | „stalled“ | „stalled“ | „stalled“ after 122 s, as before |

- **The count is the lasting half.** httpx counts an answer's bytes while they come, a documented property made for this; the worker tells it every half second and the watch wants growth. It holds at any speed, and a library that changes its pieces changes nothing.
- **The piece is what a cut costs.** It is a constant of the library, no setting: a version that does not read it loads as before, and a test is red (on `release/2.41`, whose image takes the newest library, the image's smoke too). A line of 5 Gbit/s needs 0.8 s of CPU for 512 MB instead of 0.6; an ext4 disk gets the same number of writes (191 of 210 MB), so an SD card feels nothing.
- **The library's own end.** It asks for the rest of a file after a connection that was closed, never after one that was reset, as a lost network can do to all of them at once. The worker lets a reset end like a close. And a connection that cannot be opened ends the whole download, whatever is there: `_fetch` tries on while tries bring files, ten times without one.
- **What a next download can use.** Within one download everything whole, and of a file under way all but the last piece. Once the worker is ended nothing is kept, on purpose: a folder that is half a dataset beside the student's own would need rules of its own (whose it is, how old, when it goes), and what used to end a working download is gone.
- **The watch counted every change**, so a file the library gave up, which it removes, bought a dead line another 120 s. Only growth counts now.

**The way up, the same class.** hf_xet sends up to 64 MB in one request and ends it after 300 s, however well it goes. A video of 12 MB at a classroom's share of 2 Mbit/s: five requests of 5 MB each, 27.8 MB sent, and after 1,821 s „Das Hochladen kommt nicht mehr voran“. Every video longer than about 12 s, every time. And the worker's own watch heard of a file when it was whole. Now hf_xet's own count reaches the watch, and a request has five hours: the same video goes up in 794 s, in one request. A line that is dead is found after 30 min, as before.

**Progress has to be worth something** (the check of this repair, the same day). The first watch took any byte for progress. A line that brought one byte every 100 s was „loading“ after 50 minutes with 760 bytes, and behind a proxy that answers „the rest, please“ with the whole file a line that is cut went round for good; before, both had ended within two minutes. Now the count is how far each file has come, and a line below 512 bytes a second over the 120 s is dead, up as well over its own times. Of 15 pupils with eight connections each behind one line of 1 Mbit/s (Linux TCP, one router queue, delays of 10 to 150 ms) the one with the least got 1,738 bytes a second in his worst 15 seconds. After 486 cuts of one file Python's recursion limit had ended it, because the library asks for the rest by calling itself: the worker has more room now. And the five hours of an upload's request had held for downloads of the same process too.

**Against the real Hugging Face** (a public dataset, no token, a proxy that slows the line to 2 Mbit/s and cuts every connection after 12 s): counted 7.7 of 7.9 MB, continued at byte 2,031,616 and 4,718,592, whole after 37 s.
