# 2026-12-25 — the native proof in parts

- **Why.** Every pull request that touches the native app waited for one job: `native/tests` took 78 minutes on Windows and 72 on Linux in run 51711727596, every other job under 40. The arm bridge, the simulated arm and the sandbox's search had made it that in two days, and its bound of 9 000 s was no longer twice the worst time.
- **What.** Three machines for the native tests on each system, two for Windows' server suite, which was next with 39 minutes. Linux' server suite stays whole. A pull request alone is through in 30 to 40 minutes.
- **How.** Whole files, dealt out by the seconds they took: no file of the native tests takes more than seven minutes, so nothing had to be cut inside a file. An option of both conftests chooses the part before a file of another one is even imported. What was looked at and left: the files on the command line (Windows ends one at 8 191 characters), an environment variable (it would choose tests that the command line does not show), a sharding plugin (a new locked package that cuts files apart).
- **Complete by construction.** Every file is dealt to exactly one part, also one nobody has measured; the table of times only decides which. One test collects the whole and every part on each system and compares them.
- **The first run of its own** (51727615085, three others beside it): every part green, every test of the whole in exactly one (compared test by test by the checker: 3 449 on Linux, 3 689 and 5 858 on Windows). The longest parts took 35 minutes on Windows and 31 on Linux, on slower machines than the times before came from; the files are dealt anew by it and the bounds are twice its times.
- **What it costs.** 41 jobs instead of 36, 336 runner minutes measured instead of about 300. GitHub runs about twenty at once and takes the waiting ones in no order. Everybody is through sooner however many wait, and from three at once on the short answers come later, because long jobs hold the places. Computed by the checker on 20 places, in minutes, before and now:

  | Pull requests at once | All of them through | The checks beside the proof answered |
  |---|---|---|
  | 1 | 79, now 30 | 22, now 22 |
  | 2 | 80, now 49 | 23, now 29 (one time in ten 42) |
  | 3 | 92, now 59 | 35, now 48 |
  | 4 | 101, now 77 | 45, now 66 |
  | 5 | 116, now 92 | 62, now 81 |

  In the real run beside three others the parts began 1 to 35 minutes after it was made and the last was through after 61.
- **Two reds of its own on GitHub.** Its test chose what to compare by an `if` on the platform, which the fence of the day before forbids; any machine would have shown it, and the fence had not been run. And a part asked the table for the platform the module was imported on, so on Linux a test that said „a workstation" got Linux' table. The platform has to be given now, and both files were run with Linux, Windows and macOS reported.
- Decided by the conductor under `docs/decisions/D-20261224-the-conductor-decides.md`; no check was taken out or loosened.
