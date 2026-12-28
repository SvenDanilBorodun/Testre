---
paths:
  - "native/engine/edubotics_robot/arm_bridge/teleop.py"
  - "native/engine/edubotics_robot/arm_bridge/sync_glide.py"
  - "native/engine/edubotics_robot/arm_bridge/leader_action.py"
  - "native/tests/test_leader_action.py"
  - "native/tests/test_leader_answers_on_a_full_pc.py"
  - "native/tests/test_recorded_instants_walk.py"
  - "native/tests/test_v1_records_end_to_end.py"
  - "native/tests/tools/led_arm.py"
  - "native/tests/test_sync_glide.py"
  - "native/tests/test_teleop_gates.py"
  - "native/tests/test_link_loss_flow.py"
  - "native/tests/test_leader_lesson.py"
  - "native/tests/test_leader_and_model.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/armlink/edubotics_armlink/link.py"
  - "native/armlink/edubotics_armlink/teleop.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/guarded_glide.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/may_move.py"
  - "native/engine/edubotics_robot/arm_bridge/rail.py"
  - "native/engine/edubotics_robot/arm_bridge/activation.py"
  - "native/engine/edubotics_robot/arm_bridge/events.py"
  - "native/engine/edubotics_robot/arm_bridge/readings.py"
  - "native/engine/edubotics_robot/texts_de.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/safety/collision_monitor.py"
---

# native-leader

_Spec C, C5-01 and C5-02: the V1's leader arm in the native app, what it says and when it leads. The arm bridge around it is `native-arm-bridge.md`. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The leader's readings (`leader_action.py`; spec C, C5-01)

- **`/leader/action` is what the hand did**: the leader's reading in the follower's joints before any clamp, dated by the middle of the arm link's question and its answer. The rail's rows are what the arm was told.
- **Every reading says how sure its time is, and none is left out for being slow.** The middle is wrong by half of the answer's time at most (2 ms on a quiet PC, 70 on a full one, seconds after a stand-still of the arm link), and that half goes along in the row's only point (its time from start). The recorder judges a frame by the worst its reading can be (`TakeIntegrity.add`), so a stand-still between question and answer is a hole like any other. Never put a bound on the answer's time instead: 20 ms and 100 ms were tried, and on a full Windows PC each made holes the PC had not left, while a frame that does not get a slow reading gets the one before it, which is further away still (`test_a_slow_answer_is_worth_more_than_the_one_before_it`). Only a reading with a servo missing goes nowhere; it is counted and told in the log (`LeaderAction.tell`). `test_leader_answers_on_a_full_pc.py` measures the answers on the computer it runs on; the bench has a real CH343 (X12).
- **Only while the arm follows** (`follows`: the teleoperation is `on` and the leader `ok`). The arm link reads the leader from the first PREPARE on, and an arm link that is gone sends no word about the teleoperation any more, only that no leader is there.
- `leader_action.STATE_TOPIC`, latched, says it to the node, which refuses a recording by it.
- **`test_v1_records_end_to_end.py` holds every frame against the hand**, in milliseconds, through every process of the product (`tools/led_arm.py`: the leader's pose is a function of the clock that can be read backwards, each picture shows when it was taken), and against the readings there were: how old a value is says how busy the PC was, how many newer ones there were (two at most, `newer_readings`) says whether the recorder took what it had. LeRobot reads the dataset back in a process of its own (`led_arm.Dataset`). `test_recorded_instants_walk.py` does it for 400 takes with stalls drawn at random, without processes: no kept frame holds an action a quarter of a second or more away from it, on either side.

## The leader leads (`teleop.py`, `sync_glide.py`; spec C, C5-02)

- **It begins with a student's press and with nothing else**: as the last part of „Roboter aktivieren“, or with „Leader verbinden“ on an active robot. A cable that is back, a PC that goes on and a new environment begin nothing.
- **Whether the arm follows is asked, never remembered** (`Teleop.follows`, the arm link's own word). The rail, the card, the station's row and the node's five gates (`collision_monitor.py::CollisionMonitorMixin.leader_appears_active`) go by that one word. An answer alone proves neither a start nor an end: „busy“ may hide either.
- **Home, PREPARE, a glide, PREPARE, `teleop_on`.** A leader within `CLOSE_RAD` of what the servos are told is followed at once, without a glide, and a glide begins there as well (`readings.begins_at`): by the reading a hanging arm is elsewhere, and drops first. Else the node plans the way (`guarded_glide.py`: the home glide's ladder over the table, beside the tower, 1 rad/s at most); the bridge moves. The start's bound is the arm link's (0.30 rad, three looks): never a second one here, and none for how fast the leader moves: no hand rests, and what counts is where the leader is when the arm has come (`D-20261227-a-start-asks-for-no-still-leader`).
- **Of the claw every look takes where it is told to be, of the five arm joints where they stand** (`begins_at` here, `link.py::follows_from` in the arm link). An object holds the claw off its goal: by its reading no start got past one. What holds an arm joint more than 0.30 rad off is in the arm's way, and the student reads that (`FOLLOWER_HELD_UP_DE`, `LEADER_TOO_LOW_DE`).
- **The leader and a trained model never share the arm, and whoever has it keeps it** (`test_leader_and_model.py`: each pair, through every process). „Leader verbinden“ and „Leader prüfen“ ask one question first, `Teleop._whose_de`: the rail is claimed for only reading the leader as well, and a claim ends a cloud run. A model's start asks `may_move.refusal_de()`, whose answer names the leader (`Rail.refusal_de`: `claimed_de` before `shut_de`). A leader that is broken, unplugged or switched off keeps no model from the arm.
- **A start that is none ends with `teleop_off`**, or the arm link goes on reading the leader and a late start could still come true after the student has read that there is none. The way there may still lie in the pipe, and the robot stays active, so a stop is due as well (`Rail.take_back`).
- **A leader that is gone costs no activation** (`Teleop.on_teleop_state`): nothing has latched the board yet, so it goes into `hold` at once, inside the second after which it would latch; the robot stays active and the sentence names „Leader verbinden“. What does latch the board is an interrupted motion like any other (`Events.over`).
- **The student's switch stands across activations** (`switched_on`), and so does the wish: „Leader verbinden“ on a robot that has to be activated first is refused, and the next activation brings the leader. A kit without one ends its activation „aktiv“ after the way home (owner R6).
- **A leader that cannot lead costs no activation** (`D-20261227-a-leader-s-fault-costs-no-activation`): the arm is home, the robot is active, and the card says why the leader does not lead (`Teleop.gone_de`). It fails there only for what is the arm's, and looks at the arm for that (`activation.py::Activation._stands`), not at the answer's code.
- **Who switches off says what he has seen**: „abgeschaltet“ only behind a reading that shows the arm standing, whatever the answer was.
- **A leader that is not limp is shown and never repaired**: spec B's sentence, in its row until the next look. One the arm link's scan finds in part (a loose plug) has its row and its sentence too, and counts as no leader.
- **How far the arm jumps after a stand-still of the PC under a second is bounded by the servo's own `Acceleration` alone**, decided so for now (`docs/KNOWN-ISSUES.md`, „A PC that stands still while a hand leads“): add no limit here.
- `test_leader_lesson.py` is the whole of it from the page's routes to the dataset; `test_teleop_gates.py` presses every button that would move the arm beside a leader that leads and looks at what reached the board: a new such button joins it. „Vormachen“ with the leader alone needs it to lead.
