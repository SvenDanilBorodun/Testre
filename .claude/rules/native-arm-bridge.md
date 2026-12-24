---
paths:
  - "native/engine/edubotics_robot/arm_bridge/**"
  - "native/engine/edubotics_robot/thread_budget.py"
  - "native/engine/edubotics_robot/texts_de.py"
  - "native/engine/edubotics_proc/board_finding.py"
  - "native/engine/edubotics_station/armlink_adapter.py"
  - "native/engine/edubotics_station/arm_fallback.py"
  - "native/tests/test_arm_bridge_*.py"
  - "native/tests/test_activation_bridge.py"
  - "native/tests/test_tower_state_bridge.py"
  - "native/tests/test_heartbeat_budget.py"
  - "native/tests/test_clock_jump.py"
  - "native/tests/test_arm_fallback.py"
  - "native/tests/test_no_devboard_import.py"
  - "native/tests/tools/fake_link.py"
  - "native/tests/tools/board_rig.py"
  - "native/tests/tools/bridge_rig.py"
  - "native/tests/tools/real_tier.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_robot/bootstrap.py"
  - "native/engine/edubotics_runtime/cospin.py"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/texts_de.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/packaging/import_roots.py"
  - "native/tests/test_station_children.py"
  - "native/tests/test_import_roots.py"
  - "native/tests/tools/product_path.py"
  - "native/armlink/edubotics_armlink/client.py"
  - "native/armlink/edubotics_armlink/rail.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/communication/communicator.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/physical_ai_server.py"
  - "robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py"
  - "robotis_ai_setup/docker/open_manipulator/activation_agent.py"
---

# native-arm-bridge

_Spec C, C4-09: the arm bridge of the native app, between today's node and spec B's arm link: the heartbeat, the rail, the arm's power, the way home, the activation, what the arm reports, the robot tier's thread budget, and the station's look at the arms. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## What it may and may not

- **Nothing here is a safety stop** (Rule §2). The board stops the arm, the floor and the tower are today's driver's functions, and the bridge asks them before it sends. A guard somebody misses here is reported to the owner, never added.
- **Nothing moves before a student presses „Roboter aktivieren“, and no variable or setting changes that** (owner Q-C6). `EDUBOTICS_REQUIRE_ACTIVATION` does not exist in the native app. Before the press the board hears heartbeats and the `energise` of the start, which holds every joint where it stands or, if it stands a little outside its window, draws it to the window's edge. **It is no harmless request**: a joint far outside would be turned back through up to half a circle, which is why the look comes first.
- **Only an activation clears a latch**, right before its glide and only once the floor and the tower allow it; never `collision` (C5-03) nor `bus_fault` (it clears itself). A refused glide leaves the latch, so no program moves an arm nobody freed.
- **The driver judges with the board's numbers.** `arm_bridge/driver.py` is the one import of the driver and the agent; it hides `driver.SETTINGS` (the five Feetech knobs and `EDUBOTICS_HOME_FLOOR_TOL_M`) from them. A new module-level read of the driver joins that list (`test_arm_bridge_driver.py` fails until it does). The import puts the arm container's folder first on the path, so `install()` runs again after it.

## The link (`link_iface.py`)

- `link_adapter.py` is the only module of the tier that imports spec B's client; `tools/fake_link.py` is the same interface for the tests, and `test_arm_bridge_link.py` holds both to one contract, the real one with spec B's arm link and soft board. A change of the interface goes through that test first.
- **The three callbacks come on the thread that also brings the answers.** A callback that waits for an answer, for `Rail._lock`, or for a full pipe stops everything. So `Rail.interrupted` only sets what others look at, a run ends through a timer of the server node, and the rows go to the station from a thread of their own (`events.Rows`).
- **A reading is judged before it wakes whoever waits for it** (`ArmBridge._on_sample`): a latch whose event got lost comes with it, and so does „look again“ after a silent bus. What asks the link for an answer never runs under a lock such a callback may want (`ArmBridge._why_unseen` asks nobody).
- `connect` once and before the node file's import: the arm link looks at the ports before it reads its pipe, so `busy` means "not yet", and a second hello is refused as a second client.
- **The bridge's node is made inside `rclpy.init()`** (`cospin.at_init`): the rail needs its reader before the server node exists, and a node needs a context.

## What a heartbeat says (`heartbeat.py`)

A worker of the node ran, and the node's sensor loop (`_sensor_alive_mono`) turned within 0.25 s. Never help one along: no reserved worker, no thread of its own, no missed one sent later. It ends with the context, also when the node hangs in its last work, and the board's five minutes begin there. **`thread_budget.py` is the promise that a worker is free**: a new callback group of the node, or a wait that got longer, changes `thread_budget.GROUPS` and `thread_budget.SCENARIOS` first (`test_heartbeat_budget.py`).

## The rail (`rail.py`)

- Outside a cloud run a message goes to the arm link as it was published: no clamp, no order, no check of its own.
- In a run one message is one setpoint, by joint name. One point is a rest frame at whatever time it stands (today's driver applies it at once; `EDUBOTICS_INFERENCE_NEXT_ROW=0`). Any other shape ends the run with `texts_de.CLOUD_BAD_ACTION_DE`.
- **A run ends once**, through the node's `_end_inference` in its default group, bound to that run's identity. After a latch it gets no `mode` and no setpoint any more; after an ordinary end the 20 Hz watch says `mode('hold')` until the board answered, or every later program is refused. What the run left in the queue is dropped.
- `_end_inference`, `_cloud_run`, `on_inference`, `_sensor_alive_mono` and `communicator.publish_status` are the node's; tests hold their shape.

## Power, home, activation

- **Before the torque comes on, today's driver looks** (`driver.look`: its own `probe_bus` on the reading), whoever asks: the start, the press, the torque service. On a reading that came after the question; without one there is no torque, and what is said is why nobody sees the arm. `Power._try` is the one place that asks the board. A look that refused is repeated every 5 s, as `main()` does, and uses up no try. An arm under power is never judged.
- **One torque-on goes unseen: the one after the student's own „off“** (`Power._in_the_hand`), as today; a board that restarted, a silent servo or a lost supply ends that. Whether it should look there too is the owner's: his yes takes that name out of `Power._refusal`.
- **By itself the bridge switches the arm on once, for the pair a student clicked for** (`--asked-for`, which `Machine` gives to the first pair of a click). A pair that came back by itself leaves a limp arm limp, whoever holds it, and says so; a word that is missing means the same. Three tries for what may pass; never where it would wipe out why the board let go (`torque.EXPLAINED`).
- **What came after a press wins, at every moment.** Whoever sets out for more than one request takes `Rail.generation` before its first wait (`Home.set_out`, `Rail.interrupted`'s answer) and holds it against the present before the torque-on, before the latches are cleared and before the glide is sent. A new step that clears, moves or sends does the same; `test_arm_bridge_walk.py` walks random moments through it on spec B's board.
- **`busy` is no „no“** (SPEC-B §8.12): the board may have done it. The next reading decides about the torque, the „off“ and the latches, the check of the arrival about a glide, and a `mode` counts as entered until the board answers `hold`. A refusal ends with the first reading that shows the arm under power.
- A glide needs a reading that is newer than the torque-on; there is no fallback to the pose from before. The arrival is checked as the driver does, with one judged second try, and what is missing stands on the card.
- **What ends an activation wins**: every set of its state has a number, and the activation's own thread sets nothing once another number is there.
- `has_leader` of the activation state stays `false` until C5-02 lets the arm follow one; the station's own `has_leader` is the link's verdict.

## What a student reads

- Spec B's sentence, unchanged, for every code it shows: a notice (a task status with an error, once in 5 s for a code), the arm rows, the activation's state. There is no `/edubotics/arm_events`: nothing would read it. Names of latches and events come from spec B's tables; the two are not always the same word (`runaway` and `runaway_torque_off`).
- `boot` after the first reading is a restart (`ARM_BOARD_RESTARTED_DE`, then `restart_hold`'s own); before it, the bridge met the board.
- **No sentence about an environment that ended says what the arm does then**: such a sentence is read an hour later as well. That is `/status`' `arm.warning` alone, for exactly as long as it is true (C4-08b).

## The station's side

- **No torque comes on that the station has not heard of** (`Rows.tell_now`; `torque.NOT_TOLD` when it takes nothing for a second), and `false` goes out only from a reading that shows the arm limp. So a tier's last „limp“ holds after its end. `Verdict.torqued` is false only when somebody saw the arm limp, never because time went by (a board without power lets go of nothing), and unknown once another account had the robot (`KitState.was_another_s`).
- `edubotics_proc/board_finding.py` reads what a board found on its servos, for the look and for the bridge: the reason why no torque can come, and today's two warnings (another firmware, an angular resolution that is not 1), said once for an environment.
- `armlink_adapter.ArmLink.look` asks the board for its own finding on the servos as well; `HEALS` (a joint a hand can turn back) is no reason to refuse a start. Spec B's pipe carries no port names, so `follower_port` stays empty.
- `arm_fallback.Fallback` lets go of an arm whose tier is dead: an arm link of its own each time, never beside a tier, `let_go` only on the student's word. C5-04 builds the way around it.
- `test_arm_bridge_end_to_end.py` is the real tier as a process against spec B's board: what a frozen, a killed and a hanging tier does to the arm is shown there and nowhere else.
- **A test's child that runs a process of the app takes its import path from `tools/product_path.py`** (`import_roots.ROOTS`), never from a list of its own: such a child passes on a developer's PC through its `.pth` and nowhere else (`test_import_roots.py` scans for it).
