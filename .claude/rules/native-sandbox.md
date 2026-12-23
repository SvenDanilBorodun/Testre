---
paths:
  - "native/sandbox/edubotics_sandbox/**"
  - "native/packaging/stage_sandbox.py"
  - "native/packaging/jdk.pin"
  - "native/tests/test_sandbox_*.py"
  - "native/tests/tools/fake_sandbox.py"
  - "native/tests/tools/sandbox_probes.py"
  - "native/tests/tools/sandbox_rig.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "robotis_ai_setup/docker/code_runner/runner/supervisor.py"
  - "robotis_ai_setup/docker/code_runner/runner/runner_limits.py"
  - "robotis_ai_setup/docker/code_runner/runner/student_main.py"
  - "robotis_ai_setup/docker/docker-compose.yml"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_errors_de.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_transport.py"
  - "native/tests/test_spawn_child.py"
  - "native/packaging/stage_base.ps1"
  - "native/spikes/windows/sandbox/winsta.py"
---

# native-sandbox

_Spec C, C6-03: the wall around a student's Python and Java on Windows (AppContainer + Job Object), the broker beside it, the one folder of the app a program can read. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

What a program is, how it speaks to the robot and what a fault reads like is `studio-code-runtime.md`; Rule §2's four conditions hold here too.

## The wall

- **There is no weaker sandbox to fall back to.** `Broker.make_ready` runs one Python and one Java program through everything a student's goes through before it serves anybody; when one fails the broker says `unavailable` and ends with `EXIT_UNAVAILABLE`, the robot side finds no pipe and refuses a text program with `runner_down`, and Blockly goes on. A restricted token or a job without the container would leave the network and the student's files open, and nothing that needs no administrator closes them.
- **The container has no capability, ever.** What it refuses to an honest program (`NUL`, a global pipe name, the drive's root) is a written residual, never a reason for a capability.
- **`edubotics_sandbox.CONTAINER_NAME` is one constant and `package_sid()` follows from it alone.** The installer's one entry, every account's profile and the robot tier's `CODE_PACKAGE_SID` hang on it. A second copy of the name anywhere is a sandbox whose pipe nobody can open.
- **A program is in its job from its creation** (`win_spawn._create`, `PROC_THREAD_ATTRIBUTE_JOB_LIST`), with every limit set before (`win_spawn.Job`); it inherits its three standard handles and the breakpoint pipe by an explicit list. `win_spawn.py` is the second sanctioned process start of the native app; `test_spawn_child.py` names every Win32 call it may use.
- **Closing the job's one handle ends everything in it.** So a broker that dies takes the program along; no second handle to it may exist.
- **The limits are the container's numbers in a Job's words** (`win_limits.py`; `test_sandbox_limits.py` reads the compose file and `runner_limits.py`). The processor share is one processor's worth of the PC, never a percentage of it; what protects the engine's 30 Hz is `BELOW_NORMAL_PRIORITY_CLASS`. The JVM's heap and all it takes beside it stay below the job's memory, or a full heap ends in a crash without a word. No breakaway flag, every `JOB_OBJECT_UILIMIT_`.
- **The broker itself runs below normal** (`win_spawn.step_back`): it stands outside every program's job, and an endless output keeps it as busy as the program that writes it. In the container one processor held both.
- **What a Job only reports, `broker.Run._watch` acts on.** Too many processes: ended. Memory: the program gets its own error first. Windows reports a program's FIRST refusal and no later one, so it is judged `MEMORY_GRACE_S` after that one report: ended, unless it never held half of what it may (it asked for too much at one go, and may do without). The folder: measured every `WATCH_EVERY_S`, because Windows has no limit for it. Microsoft guarantees the delivery of no message, so nothing may be concluded from a silence.

## The one folder a program writes, the one it reads

- **It writes the container's own folder** (`Container.folder`, `…\Packages\<name>\AC`) and nothing else; Windows points its temp folder there as well. The run's folder lies in it, the WHOLE of it is counted and emptied before and after every run (owner R1: between two students of one Windows account nothing stays), which is right for one run per account at a time only.
- **`run_folder.py` works with the user's full rights on what a stranger laid there.** It follows no link and no junction, neither counting nor deleting, asks each file itself for its size (a folder's word for an open file is old), counts hidden streams, and takes an entry that shuts everybody out by replacing its access list one file at a time (`win_acl.let_everybody_in`; a call that hands entries down would follow a junction).
- **It reads `<app>\sandbox\`, which `native/packaging/stage_sandbox.py` makes**: an interpreter of its own, the runner, a linked Java. The base's interpreter is not shared: CPython reads the `._pth` beside `python313.dll` before anything else and `stage_base.ps1`'s names the engine and the app's packages. Nothing with a secret or with the product's code goes into that folder; one inheritable entry (`win_acl.grant_runtime`) opens all of it. `ALL APPLICATION PACKAGES` is never relied on.
- **The runner's Java is compiled when the folder is staged, never in the container, and lies there as a jar.** The container may not read the drive's root, and whatever asks Windows for a real path does. So javac sees no class in a FOLDER of its class path (`caseMapCheck` calls `toRealPath` and answers „package … does not exist"), and no `javac` in the container gets a bare `-Xlint` (`output-file-clash`).

## The runner is today's

- **`broker.Run` and `Broker` are `supervisor.Run` and `Supervisor` with another platform under them** (`_stage`, `_spawn`, `_kill`, `_remove`, `_spawn_python`, `_spawn_java`, `_compile_java`, `set_breakpoints`). Frames, order of a run, output bounds and the connection that is a run's life live in the runner's files alone; a change there changes both products, and the POSIX half stays byte for byte what the images ship.
- **An end at a limit travels as `kind` on `exited`** (`memory`, `killed`: keys of `code_errors_de.SENTENCES`), with code −9 like every end by force. Exit codes are signed as a program writes them.
- **A breakpoint line is written by one thread of its own**, whole, the newest set only: the pipe can be full, and whoever asks for a breakpoint never waits for the program.
- **`student_main.py` is unchanged on Windows**; `student_start.py` runs before it (handle to descriptor, temp folder to the run's). It is convenience, no part of the wall.
- **A project Windows cannot hold is refused in German before it is written** (`broker.name_refusal`: two names that differ in case, a device's name).

## Tests

- `sandbox_rig.rig` gives the same tests a real wall on Windows and `fake_sandbox`'s stand-in elsewhere, so a green run on Linux says nothing about the wall. The wall is judged by the `windows` tests: `test_sandbox_escape_matrix.py` (each row with its control outside the container by the same account; an account that cannot do it itself proves nothing and skips), `test_sandbox_windows.py`, `test_sandbox_station.py`.
- `test_sandbox_station.py::Station` is the contract with the station. GitHub's machine runs in session 0: its window station admits no container, `granted_window_station` lets the tests' in and out again, and the product does nothing of the kind.
