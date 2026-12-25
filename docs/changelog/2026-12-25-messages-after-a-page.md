# 2026-12-25 — messages still appear after a page was left

- **What a student saw.** Whoever had left Aufnahme, Training, Inferenz, Daten or Roboter Studio once got no message any more, on any page, until the page was loaded anew. A box that stood there at that moment stayed.
- **Why.** `react-hot-toast` 2.6.1, in the lock since the grouped update ce73a447a (2026-12-11), so also in the schools' 2.41.12. When one listener of its store ends, its built file takes the first one off the list and not its own (`findIndex(([l])=>l===t)` compares the toaster's name, which all share; the source in the same package has it right). The first in the list is the app's `<Toaster>`.
- **What.** Exactly 2.5.2, without a range; nothing newer than 2.6.1 exists. Nothing else in the lock changed. The same in 2.41.16.
- **Why nobody saw it.** The whole suite with 2.6.1 is green but for the new file and one case of `oneRobotListener.test.jsx`, and the packages several worktrees shared by a link were older than the lock: that case was reported green with 2.5.2. `npm ci` in the worktree takes three seconds.
- **What going back would have broken without a word.** 2.6 names the boxes' container by an attribute, 2.5 by an id. The rule that keeps the boxes off „Der Arm wird weich“ used the attribute. It uses a class of ours now, and a test holds it to the container the boxes really stand in.
- **The teachers' page never had the fault.** It listens nowhere but in its `<Toaster>`, which never ends.
