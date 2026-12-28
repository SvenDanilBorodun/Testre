# 2026-12-27 — A model knows its robot, and the V1 runs its own

**What was missing.** A student could record with the V1 and train, and no V1 ran the model: `inferable` was off, on purpose.
A model of an OMX and one of a V1 have the same width and the same camera names, so every check of the start passed either on
either robot, and the first row of the wrong one is another pose.

**What tells them apart** is the training's dataset: its robot type and its joint names. An earlier plan read them from Hugging
Face at each start and went on „as today“ when that failed, which is exactly when a dataset was deleted or made private. Now the
start of a training keeps them in the row, and everything after it reads the row. Trainings from before are looked up once; only
an OMX could record then, so an unknown model runs there and nowhere else.

**The sentence for an unknown model** was to say that it „kann nur ein älteres OMX-Modell sein“. That is false for a dataset
that names no robot and for a V1's model from before the cloud half is live. It now says what is known, and what to do.

**The page says it before a GPU is rented.** The plan let the student click, wait for a GPU and then read the refusal. The list
of trainings has carried `training_params` all along, so the row itself says it.

**The older app.** A 2.41.x page and robot know none of this. In a group with both arms, the first row of a V1's model would have
thrown an OMX into a V1's pose: run with v2.41.16's own page code and node code against the API as it was, the start succeeded
and the row went out. The reserve now asks which robot stands there, and keeps a V1's model from whoever names no V1.

**Two minutes for a loose plug.** A start beside a camera that sends nothing waited out the 120 s of loading, with a rented GPU
beside it. The robot asks its own arrival counters first now, and the page sees the same facts before the click.

**A second in which the arm stood still.** The robot keeps a helper process for Hugging Face and puts it away 2.5 s after its last
task. It waited for the helper's end, a second each time, in the callback group in which the model's tick and „Stoppen“ run. A
pupil who starts a model while a recording is still being uploaded saw the arm stop in the middle of the run, by 0.9 to 1.2 s; a
short pause of the PC right before it added up to 1.8 s. The run went on each time, since the board's heartbeat has a group of
its own. It showed as a test of a pause that was red now and then: it looked at just that second.

The first cure gave the helper's callbacks a group of their own, and they went on waiting there: in two scenarios that is a
seventh of the node's eight workers, and the heartbeat is promised two. The next thought was a thread for the waiting. But there
was nothing to wait for: the helper had hardly ever ended by itself in its second and was killed after it, an idle one has
nothing to finish, and a cancelled or stalled one is stopped because it shall not. Now it is killed at once and nobody waits: 0.3 ms
instead of a second, gone after 2 to 59 ms. The one exception is the node's own end: there a process that is still dying was left
behind now and then, on a busy PC, and nobody else is kept waiting. The group stays for the order of the two. Cancelling an upload slept 1.5 s in
its callback to say three times that nothing is worked on; once is enough. And an upload's end waited up to a second for what the
upload says of itself; the next look tells it.

**Pictures.** The V1's cameras hand over quality 95. Over 96 000 bytes a picture is encoded once more, by the client's own
thread: 2 to 5 ms each on a Mac, 110 kB to 70 kB for a desk with a little grain.

**Measured** on a Mac against the simulated arm: 0.21 s from the start to the first action sent to the arm, with a cloud that answers in 80 ms;
60 to 65 ms behind the plan, 0.004 rad off it at most, up to 160 ms and 0.018 rad with the machine under load. A healthy camera's
first picture was there within the first second after the node's boot, in five starts.

**What the check found.** A model moved the arm of a robot nobody had activated, and so did a jog, a playback and a program: the
owner's word is that nothing moves before the press, and the rail that every movement goes over was open until something had
interrupted one. It is shut from the start now, and a start that would claim the arm or rent a GPU asks first. A V1 whose student
chose an old model rented a GPU to hear no: the cloud asks the dataset before that now. And a camera that was never plugged in was
waited for over two minutes without a word; the page names it. A model whose row names no robot is shut in the list of a V1, with that
reason: beside a cloud that does not keep the robot yet, each click had started a GPU and told the student to train a new one.

Two doors were left beside the shut rail. The driver's two services for its own way home moved the arm before any press, and
nobody in the native app called them: they are out. And a second press that came to nothing left the rail open from the first one,
so the page said „nicht aktiviert“ and shut the models while a jog still moved the arm. The card shuts the rail now, whenever it
says that.

The check of the joined cloud (28 December) found the price of that question for the schools of today: each start of a model from
before asked Hugging Face for its robot, also for a 2.41.x page, which ignores the answer. With thirty starts at once and a Hugging Face
that needs ten seconds, a start took 14 seconds instead of 4. Only a page that names its robot is asked for now. And two things in a
model's start pose failed the reserve instead of reading as no pose: a number of 400 digits, and half a Unicode character in a
joint's name, the latter after the GPU had begun. The same half character in a dataset's own robot type or joint names counts as not
said.
