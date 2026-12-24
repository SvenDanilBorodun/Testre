# 2026-12-23 — LeRobot no longer replaces a dataset by the older one on Hugging Face

LeRobot takes any file it does not find for „this dataset is not on this disk“, asks Hugging Face for the same name and downloads what is there into the folder it was given. For someone who opens a stranger's dataset that is a convenience. For a student who uploaded two episodes and recorded a third, one lost old file was enough: the next Start said „opened“, `info.json` counted two episodes again, and the next take was recorded over the third. Public datasets are read without a login, and public is the page's default. Found by the independent check of C5-08.

- **Measured** beside a real Hub on 127.0.0.1 with the older copy, on LeRobot 0.6.1 and on 0.5.1, the students' one: of seven files that can be lost, six changed the student's dataset at the next Start.
- **The names nobody owns.** Our own integrity gate and the check of an edit open a dataset as `integrity/check` and `verify/check`. Whoever registered these names on Hugging Face could have written into a student's dataset.
- **The fix.** One module of ours hands out LeRobot's dataset class with that way closed for the whole process; the error that sent LeRobot to the Hub comes up instead, nothing is asked, no byte changes. A test holds that nothing else in the package opens a dataset.
- **Weighed against it.** `HF_HUB_OFFLINE` closes our own uploads too. Overriding the wrapper's methods misses the metadata class, which LeRobot makes itself. A look at the files before each open repeats what LeRobot looks for and is late by one file.
