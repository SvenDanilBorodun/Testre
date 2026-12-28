---
paths:
  - "native/firmware/core/collision.*"
  - "native/firmware/core/gravity.*"
  - "native/firmware/core/kernel.c"
  - "native/protocol/edubotics_boardproto/reference/collision.py"
  - "native/protocol/vectors/gen_collision_vectors.py"
  - "native/bench/b6_*.py"
  - "native/bench/lib/payload.py"
  - "native/bench/lib/other_stops.py"
  - "native/bench/lib/trips.py"
  - "robotis_ai_setup/tests/test_native_collision*.py"
  - "robotis_ai_setup/tests/native_collision_arms.py"
  - "robotis_ai_setup/tests/test_native_bench_other_stops.py"
  - "robotis_ai_setup/tests/test_native_bench_play_stop.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/protocol/arm_spec.py"
  - "native/protocol/edubotics_boardproto/arm_spec_gen.py"
  - "native/bench/lib/announce.py"
  - "native/bench/lib/hat_arm.py"
  - "native/bench/lib/records.py"
  - "native/bench/proposed_values.py"
  - "native/bench/sitting.py"
---

# native-collision-stop

_The V1 board's collision stop (spec B, B16): what it judges and what it does not, its model, and the bench programs that fit and test it. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`. The firmware around it: `.claude/rules/native-firmware.md`._

## The board

- **The collision stop (B16: `collision.c`, `gravity.c`) computes in float32 on the bus task, after the watchdogs and before the cycle's commands.** The ESP32 has a single-precision FPU, and FreeRTOS keeps its registers per task because each task is pinned to its core; a `double` there would be software. Its state is the bus task's alone; its latch reaches the host like every other and is one of the board's counted stops: one number for a trip, none for its second hold, and no order from before it is done (`test_native_collision.py::ACollisionIsAStop`). Without the place of one of joints 1 to 5 it judges no load of joints 2 to 4; a motion then ends by `SILENT_GOAL_TICKS` (`native-firmware.md`).
- **Until a B6 record names its model (`COLLISION_FIT_RECORD`) it is armed only in what CONFIG key 1 names**, never in TELEOP by itself: with the URDF's masses a sound arm at rest reads as a push. The record's name is the one switch (`BP_COLLISION_FITTED`, rendered with the constants); a host test asks for the fitted stop with `BP_TEST_FITTED`, which no firmware build takes (`test_native_collision.py::Unfitted`, `test_native_collision_arms.py`).
- **`collision.c` refuses a `prod` image until its model is a B6 record's**, so `firmware-build`'s `prod` step fails on a branch that carries the design values: that is the rule, not a defect.
- **It stops an arm that stands on something and looks away while one is led**: a contact does not bring the joints of a led arm to rest, so until the leader stops only the servos' torque limit bounds the force; no text may promise more.
- **HOLD_MEASURED** (its hold, and STOP's) is the reading plus the hang the model gives (`bp_collision_hold`, vector family `hold`): a bare reading as the goal lets the arm sink by its hang each time it is taken.
- **What the claw carries reads as a push**: θ = what `COLLISION_PAYLOAD_G` asks of the joint + max(6σ, 100) (`native/bench/lib/payload.py`, `b6_fit.py`), the 15 N held over the whole reach; the renderer takes a fit only with its records' ids and without design values.
- **`--qemu-vectors` judges the stop's `gravity` and `collision` like the other families, though they are float**: each judges its own tolerance and its hash covers only what is exact; the worst deviation stands in the manifest (`qemu_max_err`).

## The bench (B6, X11: sittings 7 and 8)

- **Nobody at the bench believes in a collision stop that is not there**: every program that has the board move the arm says in its announcement whether it is armed (`announce.COLLISION`, or its own `stop`), and the pages print it. A run that tests the stop needs the board's own word that it is armed (STATE flags), or it fails; a trip that nobody asked for fails the case it happened in (`hat_arm.trip_said`). The maps are true of the arm and outlive new images (`records.THE_ARM`); `b6_fit.py` gives no numbers for the arm spec before the scale and the corrected masses (`not_taken_over`), and what tests the stop waits for images that carry the newest evaluation's numbers (`sitting.py::on_the_board`).
- **Whether the stop ever took a sound arm for a collision is answered from the list of trips alone** (`trips.py`, gate `TRIP`): never from a run that was made again and was quiet, never from the samples a record kept, never from an evaluation that passed. Each of the three has hidden a trip once. A trip is saved in the moment the board says it (`HatArm`, `Pair`), whoever drives; without a word on what touched the arm it counts as nothing; no change of the arm, the image or the numbers takes it away, and `proposed_values.py::_threshold` names every one in the sentence the owner signs. Around a trip a half hour keeps every cycle, not every other one, so that the evaluation sees it too.
- **A current belongs to its cycle, not to the message before it.** Only the bench image sends the servos' currents; they come behind the STATE, through the arm link also behind later samples or not at all. `HatArm` joins them by the board's time, the half hour by the cycle once the recording is over (`b6_collision.py::with_currents`); a cycle without them says `CURRENT_UNREAD`, never 0.
