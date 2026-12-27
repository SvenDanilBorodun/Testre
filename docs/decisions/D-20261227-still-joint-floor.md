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
at all. No check saw it and nobody told the student. Found by the review of the data path on 2026-12-27.

## Options
- **Leave it, as LeRobot does.** Its issue 5289 (8 November 2026, a real arm with ACT) is open; LeRobot 0.7.1 and its `main` of 24 December
  still divide by the bare spread.
- **At least 0.01, state and action**, as the authors of ACT do (tonyzhaozh/act `742c753c`, `utils.py::get_norm_stats`, lines 97 and 102), and
  Mobile ALOHA after them.
- **Do not scale such a joint at all**, as Diffusion Policy and UMI do under a spread of 0.0001 (`normalizer.py`). A claw with an encoder's noise
  lies above that limit, so it would not have helped here.
- **Tell the student** or refuse the dataset. The recording is good; there is nothing for a student to repair.
- **Raise the spread when the robot runs the model.** It helps finished models too, but the training itself still spends its effort on the noise of
  a joint that does not move, and the inference app's answer would differ from LeRobot's own.

## Decision
The second. The worker (`training_handler._prepare_statistics`, `MIN_JOINT_SPREAD`) raises the spread of `observation.state` and `action` to at
least 0.01 in LeRobot's own copy of the dataset on the training host, before LeRobot starts, for a fresh start, a resume and a continuation.

- **0.01 is an angle in radians**, for both arms and for the claw, which is recorded as its servo's angle: a third of a degree of spread, 6.5 steps of
  the encoder, 3 mm at a reach of 0.3 m.
- LeRobot stays unmodified, and so do its command, `train_config.json`, the pictures' statistics and the student's dataset. Where every joint moves,
  the training is the old one bit for bit (weights, optimizer and losses compared).
- **A model that was trained without the floor gets it when it is resumed or continued**, with no special case: LeRobot takes the scaling from the dataset
  there, not from the checkpoint. Measured: with the floor and not one more step the same model is off by 0.030 instead of 0.128 rad at one
  degree, and by nothing more at none.

## Consequences
- Datasets that are on Hugging Face already profit with their next training.
- A joint that moved by less than 0.01 rad on purpose still learns its movement (off by 0.0005 instead of 0.0004 rad). Only when an older model is
  continued it is off by up to 0.4 degrees at first, for about a hundred steps.
- It reaches a school only with a new trainer image and the API that names it (Rule §3): the release decides when.
- Reopens when LeRobot brings a floor of its own (then ours goes with the bump of Rule §5), or when an arm records something else than radians.
