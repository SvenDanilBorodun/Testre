---
paths:
  - "native/tests/test_wire_inventory.py"
  - "native/tests/fixtures/wire_manifest.json"
  - "physical_ai_tools/physical_ai_manager/src/__tests__/wireInventory.test.js"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_sources.py"
  - "native/engine/edubotics_robot/rosbridge.py"
  - "physical_ai_tools/physical_ai_manager/src/hooks/useRosTopic.js"
  - "physical_ai_tools/physical_ai_manager/src/hooks/__tests__/rosReconnectFence.test.js"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/communication/communicator.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/robot_profiles.py"
---

# native-wire-inventory

_The wire inventory (spec C, C4-02; typed by C4-02b): the manifest of every ROS name and type between React and the robot, the robot's half and React's half that hold the code to it, and what each refuses. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## One truth, checked from both sides

- **The manifest.** `native/tests/fixtures/wire_manifest.json` (test data; nothing in the engine reads it) maps every ROS name the server package serves (`served`) and every name React hands rosbridge (`used`) to its type, `pkg/msg/Name` or `pkg/srv/Name`, plus the exceptions (`allowlist`, three, each with its reason; `arm_side`, the seven names the arm and camera side serve, typed, derived from the files `native/engine/edubotics_sources.py` lists) and `camera_topics` (the config's `camera_topic_list`). A changed ROS name or type changes the code and the manifest in one commit.
- **Why types.** The type is the form rosbridge 2.4.2 compares a subscription with. Another type is refused, `TypeConflictException`, when it is the topic's first rosbridge subscription, and the page hears nothing; after a subscription with the served type it is only logged. A service call's type rosbridge ignores; a Service's type is held anyway: a declaration that must be true, already checked if a later rosbridge compares it.
- **The robot's half**, `native/tests/test_wire_inventory.py`, derives the served names by AST and their types through the imports: a name bound on its scope chain only by imports of one class from `<pkg>.<msg|srv>`, or the module's one `types.SimpleNamespace` member of that name, its root no import and the member never written by its name. It holds them to the manifest and asserts served equals used up to the exceptions, name for name and type for type. It holds one type per name, and every subscription and client of the package and the arm side to the type its name is served with:
  - a config-made one through the type skeleton of `init_subscribers`' loops: only what decides a topic or a type is pinned, every `create_publisher` of a statement kept;
  - a name read off the robot profile as every value the registry's profiles carry when `robot_profiles` is imported. Its holders are pinned to `robot_profiles.resolve`, `ROBOT_PROFILES` is read only through its module, and that module joins the ones `untouched_modules` holds;
  - the OMX gpio state, decided at run time, is `RUN_TIME_CONSUMERS`; the names only code it does not read serves are `CONSUMED_ELSEWHERE`.

  Every manifest type must be one C4-03's registry builds, named as rosbridge names the class. Each comparison is a function with a unit test per kind of problem, and its real-tree checks are pinned (`PYTHON_PINNED`).
- **React's half**, `physical_ai_manager/src/__tests__/wireInventory.test.js`, runs in react-tests. It derives the used names and types with a real parser and scope analyser (eslint's own `Linter`: espree and eslint-scope, nothing installed for it), and holds them to the manifest:
  - a name and its type are read JOINTLY, once per call context, so a caller's name pairs only with its own type;
  - `pkg/Name` takes the endpoint's kind, and a stream topic has the compressed image type web_video_server's ros_compressed streamer subscribes with;
  - every topic factory call's options are held to `TOPIC_OPTION_KEYS`.

## Both fail closed on the forms they name

- **A name or a type** resolves through every binding, table, import, parameter, component prop and hook result to a literal or a module constant, or the test fails. Refused:
  - an alias, `.call`/`.apply`/`.bind`, renamed destructuring, a spread or computed key, a re-export;
  - a run-time import other than react's `lazy(() => import(…))`;
  - a roslib operation the reader does not follow, `.socket` among them;
  - a table member written by assignment, destructuring or a loop;
  - `getattr`, an action server, a lifecycle publisher, a name without a type.
- **Outside the connection manager** a `WebSocket` (by name, string or template) and an object literal whose `op` is one of rosbridge's are refused.
- **A code file React's readers do not parse** fails both React fences (this half and `hooks/__tests__/rosReconnectFence.test.js`): a `.mjs`, `.cjs`, `.ts`, `.tsx`, `.mts` or `.cts` under `src/`, or a module imported from outside `src/` (data, `.json`, aside).
- **A module the robot's half reads a constant or a type from** may not be written:
  - through its alias or `sys.modules`;
  - by `setattr`/`delattr`, `globals()`/`vars()`, or `exec`/`eval`/`compile`/`__setattr__`;
  - nor a constant by an attribute or a string literal named like it.

  A `setattr` with a computed name on an object reached through a variable stays unseen.
- **Six React positions carry a value the robot answers at run time** (its camera list, the calibration preview topic). Each is named, resolved to what it can carry and met exactly once; each hop from the robot's answer to it is pinned, and no function on that chain writes a `/`-led literal or template of its own.
- **React's half cannot be switched off.** The robot's half pins it where it loads the manifest and asserts on the real tree. It refuses a vitest modifier, a block comment past its header, a vitest config that narrows or excludes, and an `if:`, `continue-on-error` or `needs` on react-tests. It does not see a template literal wrapped around the pinned lines.
