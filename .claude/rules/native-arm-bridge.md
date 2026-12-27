---
paths:
  - "native/engine/edubotics_robot/arm_bridge/**"
  - "native/engine/edubotics_robot/thread_budget.py"
  - "native/engine/edubotics_robot/texts_de.py"
  - "native/engine/edubotics_proc/board_finding.py"
  - "native/engine/edubotics_proc/servo_torque.py"
  - "native/tests/test_servo_torque.py"
  - "native/engine/edubotics_station/armlink_adapter.py"
  - "native/engine/edubotics_station/arm_fallback.py"
  - "native/tests/test_arm_bridge_*.py"
  - "native/tests/test_activation_bridge.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/may_move.py"
  - "native/tests/test_tower_state_bridge.py"
  - "native/tests/test_heartbeat_budget.py"
  - "native/tests/test_clock_jump.py"
  - "native/tests/test_arm_fallback.py"
  - "native/tests/test_station_and_its_arm.py"
  - "native/tests/test_no_devboard_import.py"
  - "native/tests/test_leader_action.py"
  - "native/tests/test_two_process_clock.py"
  - "native/tests/test_leader_answers_on_a_full_pc.py"
  - "native/tests/test_recorded_instants_walk.py"
  - "native/tests/test_v1_records_end_to_end.py"
  - "native/tests/tools/led_arm.py"
  - "native/tests/tools/teleop_switch.py"
  - "native/tests/tools/fake_link.py"
  - "native/tests/tools/board_rig.py"
  - "native/tests/tools/bridge_rig.py"
  - "native/tests/tools/real_tier.py"
  - "native/tests/tools/robot_stand.py"
  - "native/tests/tools/moving_node.py"
  - "native/tests/tools/goals.py"
  - "native/tests/tools/family.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/communication/capture_timeline.py"
  - "native/engine/edubotics_robot/bootstrap.py"
  - "native/engine/edubotics_runtime/cospin.py"
  - "native/engine/edubotics_runtime/bus.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/workflow_manager.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/trajectory_builder.py"
  - "native/engine/edubotics_station/supervisor.py"
  - "native/engine/edubotics_station/arm_watch.py"
  - "native/engine/edubotics_station/texts_de.py"
  - "native/engine/edubotics_station/kit_state.py"
  - "native/packaging/import_roots.py"
  - "native/tests/test_station_children.py"
  - "native/tests/test_import_roots.py"
  - "native/tests/tools/product_path.py"
  - "native/tests/tools/arm_oracle.py"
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

- **Nothing here is a safety stop** (Rule §2). The board stops the arm, the floor and the tower are today's driver's functions, and the bridge asks them before it sends. A guard somebody misses here is reported to the owner, never added. The one thing it does by itself is to end a motion that was interrupted (`D-20261225-an-interrupted-motion-is-over`, below).
- **Nothing moves before a student presses „Roboter aktivieren“, and no variable or setting changes that** (owner Q-C6). `EDUBOTICS_REQUIRE_ACTIVATION` does not exist in the native app. **The rail is shut from the start** (`Rail._closed`, `_opened`): a jog, a playback, a program and a model all go over it, so none of them moves the arm of a robot nobody activated, and each says `texts_de.NOT_ACTIVATED_DE`. Whoever would claim the arm or rent a GPU first asks `may_move.refusal_de()` before that; the bridge answers it (`arm_bridge.connect`), and in the older products nobody does, so nothing is refused there. The bridge's own way home goes past the rail, so **an activation alone begins it**: the driver's two services for it (`/v1/home`, `/edubotics/home_arm`) are not in the native app, where nobody called them. Before the press the board hears heartbeats and the `energise` of the start, which holds every joint where it stands or, if it stands a little outside its window, draws it to the window's edge. **It is no harmless request**: a joint far outside would be turned back through up to half a circle, which is why the look comes first.
- **Only an activation clears a latch**, right before its glide and only once the floor and the tower allow it; never `collision` (C5-03) nor `bus_fault` (it clears itself). A refused glide leaves the latch, so no program moves an arm nobody freed.
- **The driver judges with the board's numbers.** `arm_bridge/driver.py` is the one import of the driver and the agent; it hides `driver.SETTINGS` (the five Feetech knobs and `EDUBOTICS_HOME_FLOOR_TOL_M`) from them. A new module-level read of the driver joins that list (`test_arm_bridge_driver.py` fails until it does). The import puts the arm container's folder first on the path, so `install()` runs again after it.

## The link (`link_iface.py`)

- `link_adapter.py` is the only module of the tier that imports spec B's client; `tools/fake_link.py` is the same interface for the tests, and `test_arm_bridge_link.py` holds both to one contract, the real one with spec B's arm link and soft board. A change of the interface goes through that test first.
- **The callbacks come on the thread that also brings the answers.** A callback that waits for an answer, for `Rail._lock`, or for a full pipe stops everything. So `Rail.interrupted` only sets what others look at, a run ends through a timer of the server node, and the rows go to the station from a thread of their own (`events.Rows`).
- **A reading is judged before it wakes whoever waits for it** (`ArmBridge._on_sample`): a latch whose event got lost comes with it, and so does „look again“ after a silent bus. What asks the link for an answer never runs under a lock such a callback may want (`ArmBridge._why_unseen` asks nobody).
- **The arm is limp only when its six servos were READ as off** (`edubotics_proc.servo_torque.ServoTorque`, for `Sample.powered` and for the station's look). STATE's `torque_mask` is what the board believes; it says 0 beside a stiff arm when another program had switched the servos on or a servo refused the board's own torque-off, and whoever reads „Der Arm ist weich“ takes hold of it. HEALTH has each servo's own Torque_Enable, 0.16 s old at most. A read from before the off says nothing after it, so for a moment `powered` is `None`: the card keeps what it said, the station hears `null`, and nobody writes `not sample.powered` where `is False` is meant. A HEALTH that counts a lost reply or a stretched cycle, or that comes later than a tenth of a second after the one before it, is not used: a servo that answers its temperature and not its torque keeps its old word under a young age, and it ended a hand guiding.
- **What is said of the arm and what a torque hangs on are two questions.** `powered` (one servo is enough) is for sentences, and it ENDS a hand guiding. A hand guiding BEGINS only with an „off“ for an arm that was under power as a whole, `Sample.whole`: all six by the board's belief, or all six read as on. When one servo was enough, a student let go of an arm of which another program held the claw, the look before the next torque-on was gone, and joint 2, which had hung past its end all along, was turned back by 105 degrees. `torqued` (all six, for motion) stays the board's belief. In doubt: the look.
- **What is decided by a reading goes by when it was true, `Sample.measured_s`, never by when it came.** When the arm link, the pipe or the tier stands still, readings pile up, and the first of them comes "now" with where the arm stood before; a hand had turned the joint, and the torque came on (12 of 12 with a real arm link stopped for 0.15 s). `Readings.after` and `now`, the silence of the board (`Power._silent_s`, by the board's own clock), what ends `coming` and a refusal, the pose a way home starts from and the arrival all count so. `readings.BoardTime` makes it: too old rather than too young, `-inf` until readings have flowed for a tenth of a second at the beginning, after a restart or after a long silence, and until then no torque; a connection that comes back forgets nothing, for the two clocks do not depend on the cable. `ClockMap` stays for the stamp of `/joint_states` and decides nothing: it calls nothing older than 0.5 s, and after 2.0 s of silence the first of a backlog is its measure. `Readings.shown` is for what is said of the arm, sentences and `held` (`test_arm_bridge_backlog.py`).
- `connect` once and before the node file's import: the arm link looks at the ports before it reads its pipe, so `busy` means "not yet", and a second hello is refused as a second client.
- **The bridge's node is made inside `rclpy.init()`** (`cospin.at_init`): the rail needs its reader before the server node exists, and a node needs a context.

## The leader's readings (`leader_action.py`; spec C, C5-01)

- **`/leader/action` is what the hand did**: the leader's reading in the follower's joints before any clamp, dated by the middle of the arm link's question and its answer. The rail's rows are what the arm was told.
- **Every reading says how sure its time is, and none is left out for being slow.** The middle is wrong by half of the answer's time at most (2 ms on a quiet PC, 70 on a full one, seconds after a stand-still of the arm link), and that half goes along in the row's only point (its time from start). The recorder judges a frame by the worst its reading can be (`TakeIntegrity.add`), so a stand-still between question and answer is a hole like any other. Never put a bound on the answer's time instead: 20 ms and 100 ms were tried, and on a full Windows PC each made holes the PC had not left, while a frame that does not get a slow reading gets the one before it, which is further away still (`test_a_slow_answer_is_worth_more_than_the_one_before_it`). Only a reading with a servo missing goes nowhere; it is counted and told in the log (`LeaderAction.tell`). `test_leader_answers_on_a_full_pc.py` measures the answers on the computer it runs on; the bench has a real CH343 (X12).
- **Only while the arm follows** (`follows`: the teleoperation is `on` and the leader `ok`). The arm link reads the leader from the first PREPARE on, and an arm link that is gone sends no word about the teleoperation any more, only that no leader is there.
- `leader_action.STATE_TOPIC`, latched, says it to the node, which refuses a recording by it. C5-02 brings the switch; until then nothing in the product turns the teleoperation on, and `tools/teleop_switch.py` does it for the tests.
- **`test_v1_records_end_to_end.py` holds every frame against the hand**, in milliseconds, through every process of the product (`tools/led_arm.py`: the leader's pose is a function of the clock that can be read backwards, each picture shows when it was taken), and against the readings there were: how old a value is says how busy the PC was, how many newer ones there were (two at most, `newer_readings`) says whether the recorder took what it had. LeRobot reads the dataset back in a process of its own (`led_arm.Dataset`). `test_recorded_instants_walk.py` does it for 400 takes with stalls drawn at random, without processes: no kept frame holds an action a quarter of a second or more away from it, on either side.

## What a heartbeat says (`heartbeat.py`)

A worker of the node ran, and the node's sensor loop (`_sensor_alive_mono`) turned within 0.25 s. Never help one along: no reserved worker, no thread of its own, no missed one sent later. It ends with the context, also when the node hangs in its last work, and the board's five minutes begin there. **`thread_budget.py` is the promise that a worker is free**: a new callback group of the node, or a wait that got longer, changes `thread_budget.GROUPS` and `thread_budget.SCENARIOS` first (`test_heartbeat_budget.py`).

## The rail (`rail.py`)

- Outside a cloud run a message goes to the arm link as it was published: no clamp, no order, no check of its own. It is a piece of a motion, and **the rail takes it in the thread that sent it** (`Rail.at_once`, over `SubscriptionHandle.at_once` of the engine's bus): `publish` returns when the arm link has answered. The node sleeps a piece's length after that and plans the next one from its END, so through a queue it never heard that one was lost, a late piece was cut short by its successor, and a jog that lost half its way answered „Bewegung ausgeführt.“ Nobody may publish on the rail while he holds `Rail._lock`. Only the rows of a cloud run go through the queue.
- **An interrupted motion is over** (`Events.over`, the one place for whatever interrupts). The rail is shut until the way home of an activation has gone through; the node's motion ends as failed by its own means (`Motions`: `_manual_stop_event`, `_manual_exit_gen`, `WorkflowManager.fail`); the board holds: one that stops by its own word brakes over the path, and a `hold` meanwhile would stop it dead, so it is told only if it still moves in its next reading; card, notice and program carry one sentence, what happened and what to press (`texts_de.over`). A program that stood between two motions is over too: it goes on from `last_full_joints`, not from a reading. What makes the card say „failed“ shuts the rail also when nothing moved; a second without a heartbeat and somebody else at the torque only when a motion was under way (`Motions.under_way`). A simulator run is nobody's business here. Guiding by hand works while the rail is shut.
- **Shut is worked out from numbers, nobody sets it back**: the last interruption's against that of the way home that opened it. So an interruption after that way home began keeps it shut, whichever thread speaks first. A piece of the node's takes a number too, but it is no stop (`_new(a_piece=True)`), or no press would get past a program.
- **Whatever changes what the board does is asked for in the rail's turn** (`Rail._lock`): a piece, a way home, a mode, a setpoint, and the torque-on, whose last look and request stand in one `Rail.turn`. The board stops what it runs for an ENERGISE and says nothing, so one that left 3 ms behind a piece made the next one jump by 0.38 rad; a piece takes a number before the turn ends, and the look sees it. Two are not in it: the student's „off“, which waits for nobody and after which no piece is taken, and `clear_latch`, before which `claim` has ended the pieces.
- The node asks for the torque itself (`Motions.asks_for_the_torque`) before a jog and a program, and when somebody locks the arm again, which it never refuses, not during a program either. That interrupts nobody and takes no number. An arm that is another's (`Services._is_anothers`: a way home's, a program's, or nobody's while the rail is shut) and that is under power is not asked for: the node hears „yes“, and what it sends next the rail judges. **That is looked at once, in the turn, by the fresh reading of `Power._look_and_ask`**: a look before the turn went by a reading that a standstill of the arm link had made too old, and the torque-on fell into the piece that ran. A „no“ there told the student to restart the environment and kept the hand control for 30 s. A playback the node ends when the arm is locked, and there the ENERGISE is what stops it at once.
- **The card and the rail are of one mind, and what is refused says the sentence that leads out**: whenever the card says that the robot is not activated, the rail is shut with that card's sentence (`Rail.shut`, from `Activation._set`, the one place), so a second press that comes to nothing takes the first one back. A cloud run ends with that sentence, and a jog, a playback and a program bring it as a notice (`Events.broken`). **The notice is the one box**: it reaches the student on every page, so a program that `WorkflowManager.fail` ends sends its reason in a status of its own behind the end: the red line at the program, while the page opens a box for an `error` that comes with the end. While an activation has the arm it is `NOT_WHILE_ACTIVATING_DE`. No sentence promises what may still be refused.
- `test_arm_bridge_interrupted.py` and `test_arm_bridge_interrupted_walk.py` run the node's own hand control, playback, torque switch and `WorkflowManager` (`tools/moving_node.py` borrows them) over the product's arm link and spec B's board, and read each goal off the servo bus (`tools/goals.py`). A new way to move the arm in the node joins both, and so does a new way to interrupt it.
- In a run one message is one setpoint, by joint name. One point is a rest frame at whatever time it stands (today's driver applies it at once; `EDUBOTICS_INFERENCE_NEXT_ROW=0`). Any other shape ends the run with `texts_de.CLOUD_BAD_ACTION_DE`.
- **A run ends once**, through the node's `_end_inference` in its default group, bound to that run's identity. After a latch it gets no `mode` and no setpoint any more; after an ordinary end the 20 Hz watch says `mode('hold')` until the board answered, and a piece that comes sooner says it first, under the same lock (`Rail._leave_the_run`), or every later program is refused. What the run left in the queue is dropped. One that begins while the rail is shut ends at once, with the rail's sentence.
- `_end_inference`, `_cloud_run`, `on_inference`, `_sensor_alive_mono` and `communicator.publish_status` are the node's; tests hold their shape.

## Power, home, activation

- **One function asks the board for the torque, `Power._look_and_ask`, and nothing in it waits but its first line**: a reading, today's driver's look at it (`driver.look`: its own `probe_bus`), what came later (`Rail.generation`), the request. Three times a wait stood between a judgement and the board, and what a hand or the STOP key did in it was not seen. Whatever takes time goes before it, and what was announced and does not happen is taken back. `test_arm_bridge_every_wait.py` holds its shape, and its rig finds every wait of a press by itself and lets a hand, a STOP, an „off“ and a restart fall into each: a new wait anywhere on that way is tried there without being listed.
- Without a reading there is no torque, and what is said is why nobody sees the arm. A look that refused is repeated every 5 s, as `main()` does, and uses up no try. An arm under power is never judged.
- **An „off“ waits for nobody**: it ends „by itself“ before it takes its number (`Power.tick` reads the two the other way round), the arm link takes it before whatever is queued, and an ENERGISE asked before it never lands after it; one that was handed over in the same moment lets go again itself (`Power._try`). An „on“ for the node is answered within 2.6 s (`NODE_BEFORE_S`), since the node gives up after 3.0.
- **One torque-on goes unseen: the one after the student's own „off“** (`Power.in_the_hand`), as today; a board that restarted, a silent servo, a lost supply, a lost connection or a servo somebody else switched on ends that. A follower that is `connecting` is no lost one: the arm link shakes hands anew after each answer it did not get. **It is worked out each time it is asked, and nobody sets it**: the last „off“ the board confirmed for a stiff arm, nothing that happened to the arm since that „off“ was asked for, no reading since with a servo under power. As a flag it was set by one thread, ended by another and put back by a third, and a board that restarted while a second „off“ was on its way was not looked at. `test_arm_bridge_hand_guiding.py` walks through 10 500 stories of two requests with every answer and everything that falls into them, on a clock of its own; a new way to lose or regain the arm's power joins its `HAPPENS`. The owner decided it so (2026-12-24): a look there would be a new guard.
- **By itself the bridge switches the arm on once, for the pair a student clicked for** (`--asked-for`, which `Machine` gives to the first pair of a click). A pair that came back by itself leaves a limp arm limp, whoever holds it, and says so; a word that is missing means the same. Three tries for what may pass; never against the STOP key, nor where it would wipe out why the board let go (`torque.LEFT_ALONE`).
- **What came after a press wins, at every moment.** Whoever sets out for more than one request takes `Rail.generation` before its first wait (`Home.set_out`, `Rail.interrupted`'s answer) and holds it against the present before the torque-on, before the latches are cleared and before the glide is sent. A new step that clears, moves or sends does the same; `test_arm_bridge_walk.py` walks random moments through it on spec B's board.
- **`busy` is no „no“** (SPEC-B §8.12): the board may have done it. The next reading decides about the torque, the „off“ and the latches, the check of the arrival about a glide, and a `mode` counts as entered until the board answers `hold`. A refusal ends with the first reading that shows the arm under power.
- A glide needs a reading that is newer than the torque-on; there is no fallback to the pose from before. The arrival is checked as the driver does, with one judged second try, and what is missing stands on the card.
- **What ends an activation wins**: every set of its state has a number, and the activation's own thread sets nothing once another number is there.
- **The press wins over a motion.** „Roboter aktivieren“ has the arm to itself from its first moment (`Rail.claim`), ends what the node is sending, waits until each of its motions is over (`Motions.over`, 20 s at most, or the card says why not), those too that were asked for and had not begun, and only then goes home. What a student begins on the way home is over before the rail opens. „Aktiv“ is said only of an arm that this way home brought there: somebody who lets go of it on the way has no activated robot.
- `has_leader` of the activation state stays `false` until C5-02 lets the arm follow one; the station's own `has_leader` is the link's verdict.

## What a student reads

- Spec B's sentence, unchanged but for the way on where the robot needs a new activation (`texts_de.over`), for every code it shows: a notice (a task status with an error, once in 5 s for a code), the arm rows, the activation's state. There is no `/edubotics/arm_events`: nothing would read it. Names of latches and events come from spec B's tables; the two are not always the same word (`runaway` and `runaway_torque_off`).
- Two of spec B's sentences are not true here and are replaced: `bus_ok` says that motions are possible again (`SERVOS_ANSWER_AGAIN_DE`), and those of `events.LOST_ON_THE_WAY` ask the student to try again. What only follows from the first fault is not said a second time (`events.FOLLOWS`).
- `boot` after the first reading is a restart (`ARM_BOARD_RESTARTED_DE`, then `restart_hold`'s own); before it, the bridge met the board.
- **No sentence about an environment that ended says what the arm does then**: such a sentence is read an hour later as well. That is `/status`' `arm.warning` alone, for exactly as long as it is true (C4-08b).

## The station's side

- **What the tier owes the station is `arm_watch.py`'s contract: an arm counts as held only while a tier said so lately.** `held`: within the last second a heartbeat was sent AND something came from the board, over a follower that is `ok`; and the board had that heartbeat, by its own word in every reading (`link_ok`; only while a servo is silent there is no reading) (`ArmBridge.holds`). Never „it was sent“ and never „it began once“. `torqued: true` goes out before the torque and only together with `held`, or the torque does not come (`NOT_NOW`); `false` only from a reading. A row goes out at least every 2 s (`Rows`), from the connection until the process ends, whatever the node does.
- **What was seen of the arm is true of one robot.** `KitState.robot()` changes exactly when another account had it: a random word in `owner.lock`, drawn by whoever takes the robot from somebody else before anything moves, never a file's time (two turns fit into one tick of Windows' clock). `Supervisor.robot` is the one `verdict` was seen of; `/status` calls the torque unknown when it is another. `Verdict.torqued` is false only when somebody saw the arm limp, never because time went by.
- `edubotics_proc/board_finding.py` reads what a board found on its servos and which board it is, for the look and for the bridge: the reason why no torque can come, today's two warnings (another firmware, an angular resolution that is not 1), said once for an environment, and its number (`ArmBridge.tell_the_board_to`; `native-kit-calibration.md`). **What it answers is true of the session it was asked in**: a `boot` in between, and it is asked again.
- `armlink_adapter.ArmLink.look` asks the board for its own finding on the servos as well; `HEALS` (a joint a hand can turn back) is no reason to refuse a start. Spec B's pipe carries no port names, so `follower_port` stays empty.
- `arm_fallback.Fallback` lets go of an arm whose tier is dead: an arm link of its own each time, never beside a tier, `let_go` only on the student's word. C5-04 builds the way around it.
- **The two halves meet in `test_station_and_its_arm.py`**: the whole station, its page, its real tier and spec B's arm link at `tools/robot_stand.py`, one board that outlives them all, as the real one does; what the page shows of the arm is held against the servos and the heartbeats that arrived (`robot_stand.wrong`). `tools/arm_oracle.py` walks the station beside a tier that keeps the contract, `test_station_children.py::TIERS` holds this tier to it. A new way for the two to part belongs into all three.
- `test_arm_bridge_end_to_end.py` is the real tier as a process against spec B's board: what a frozen, a killed and a hanging tier does to the arm is shown there and nowhere else.
- **A test's child that runs a process of the app takes its import path from `tools/product_path.py`** (`import_roots.ROOTS`), never from a list of its own: such a child passes on a developer's PC through its `.pth` and nowhere else (`test_import_roots.py` scans for it). A rig that kills a robot tier does it with `tools/family.py`: outside Windows nobody else ends the upload worker the tier had started, and `nobody_is_left` asks every process of the PC at the end of the test.
