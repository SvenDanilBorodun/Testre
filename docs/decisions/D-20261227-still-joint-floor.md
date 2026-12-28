---
id: D-20261227-still-joint-floor
date: 2026-12-27
status: accepted
decided-by: conductor
title: A training scales every joint as if it moved by at least 0.01 rad
supersedes:
superseded-by:
amends:
amended-by:
---

# A training scales every joint as if it moved by at least 0.01 rad

## Context
LeRobot divides state and action by each joint's spread over the dataset (its standard deviation, plus 0.00000001). A task without the claw,
pushing for example, records a claw that stands still: a spread of about 0.0003 rad, the encoder's own noise. If the claw stands one degree
differently at the run, the model sees sixty spreads, and its answer for all six joints is wrong. Measured with a small ACT on LeRobot 0.5.1
(`native/tests/fence/test_still_joint.py`): the other joints are off by 0.13 rad instead of 0.03, twice as much as an arm that does not move
at all. With pictures, a push task trained by the pod's own command for 10,000 steps, it is 0.225 instead of 0.028 rad. No check saw it and nobody told the student.

**How still a real claw is** (one OMX, four recordings, 160 takes, on the maintainer's computer): while nobody pulls the trigger its reading spreads by 0.0000 rad in the median, 0.0003 in
nine of ten rests (188, of 2 to 20 seconds) and 0.0015, one step of the encoder, at the most, also while the arm moves. And it does not stand in the same place the next time: the first frames of two
recordings lie 0.6 degrees apart in the median, 1.2 at the most. Ordering it back helps, not always: the very next
rest at the same command is 0.6 degrees or more off in 13 of 100, any two rests at the same command in 30, because the servo stops where friction lets it. So between one and
three starts in ten are off by enough to throw the arm. **All that holds only if nobody touches the trigger while recording.** Where it is used the claw begins ten takes in a row
0.005 to 0.030 rad apart (median 0.012), and from 0.009 on there is no fault. No recording here has an untouched claw in a take in which the arm works. The small ACT, three seeds, joints 1 to 4 (an arm that does not move: 0.064 rad):

| Claw in the recordings | trained | as recorded | 0.09° off (one step) | 0.35° | 0.6° | 1.1° |
|---|---|---|---|---|---|---|
| never changes (stored spread 0) | without the floor | 0.024 | 0.213 | 0.213 | 0.213 | 0.213 |
| | with it | 0.026 | 0.025 | 0.027 | 0.029 | 0.036 |
| flickers by a step (0.0003) | without the floor | 0.025 | 0.030 | 0.058 | 0.088 | 0.109 |
| | with it | 0.026 | 0.026 | 0.027 | 0.029 | 0.034 |

**What whole runs say** (simulation, the push task, 28 December; one training each, 10,000 steps). A claw that stays 1.1 degrees off: 0 of 40 cubes arrived without the floor, 38 with it; 6 degrees
off: 0 and 17. A free claw that a simulated servo brings back within 0.12 degrees costs nothing (30, 31 and 31 of 40 without the floor, 35, 35 and 36 with it: chance can make that difference).
Found by the review of the data path on 2026-12-27.

## Options
- **Leave it, as LeRobot does.** Its issue 5289 (8 November 2026, a real arm with ACT) is open; LeRobot 0.7.1 and its `main` of 24 December
  still divide by the bare spread.
- **At least 0.01, state and action**, as the authors of ACT do (tonyzhaozh/act `742c753c`, `utils.py::get_norm_stats`, lines 97 and 102), and
  Mobile ALOHA after them.
- **Do not scale such a joint at all**, as Diffusion Policy and UMI do under a spread of 0.0001 (`normalizer.py`). It helps a claw
  whose reading never changed, not one that flickers by a single step now and then: that lies above the limit.
- **Tell the student** or refuse the dataset. The recording is good; there is nothing for a student to repair.
- **A wider floor for the state, 0.05**, the action's at 0.01. On single answers it keeps the model usable with a claw that stays wide open (0.052 instead of 0.249 rad off at 45
  degrees). In whole runs it brought fewer cubes in, not more (28 instead of 36 of 40 with the claw open at the start), so by the rule fixed beforehand it was not taken.
- **Raise the spread when the robot runs the model.** It helps finished models too, but the training itself still spends its effort on the noise of
  a joint that does not move, and the inference app's answer would differ from LeRobot's own.

## Decision
The second. The worker (`training_handler._prepare_statistics`, `MIN_JOINT_SPREAD`) raises the spread of `observation.state` and `action` to at
least 0.01 in LeRobot's own copy of the dataset on the training host, before LeRobot starts, for a fresh start, a resume and a continuation.

- **0.01 is an angle in radians**, for both arms and for the claw, which is recorded as its servo's angle: a third of a degree of spread, 6.5 steps of
  the encoder, 3 mm at a reach of 0.3 m. The fault itself ends there: 1.1 degrees off, the small ACT without the floor errs by 0.109 rad at a spread of 0.0003,
  0.103 at 0.002, 0.057 at 0.0045, 0.031 at 0.009 and 0.025 at 0.018.
- LeRobot stays unmodified, and so do its command, `train_config.json`, the pictures' statistics and the student's dataset. Where every joint moves,
  the training is the old one bit for bit (weights, optimizer and losses compared).
- **A model that was trained without the floor gets it when it is resumed or continued**, with no special case: LeRobot takes the scaling from the dataset
  there, not from the checkpoint. Measured: with the floor and not one more step the same model is off by 0.030 instead of 0.128 rad at one
  degree, and by nothing more at none.

## Consequences
- Datasets that are on Hugging Face already profit with their next training.
- **It touches a joint nobody used, hardly ever another one.** In the four recordings no joint's spread lies below 0.01 rad, not in ten takes in a row either (0 of 96; the smallest, joint 5, 0.011).
- A joint that moved by less than 0.01 rad on purpose still learns its movement (off by 0.0005 instead of 0.0004 rad). Only when an older model is
  continued it is off by up to 0.4 degrees at first, for about a hundred steps.
- It reaches a school only with a new trainer image and the API that names it (Rule §3): the release decides when.
- Reopens when LeRobot brings a floor of its own (then ours goes with the bump of Rule §5), or when an arm records something else than radians.
