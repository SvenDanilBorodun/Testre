---
paths:
  - "native/sandbox/edubotics_sandbox/**"
  - "native/packaging/stage_sandbox.py"
  - "native/packaging/jdk.pin"
  - "native/tests/test_sandbox_*.py"
  - "native/tests/tools/fake_sandbox.py"
  - "native/tests/tools/sandbox_probes.py"
  - "native/tests/tools/sandbox_verdict.py"
  - "native/tests/tools/sandbox_rig.py"
  - "native/tests/tools/sandbox_at_the_screen.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_proc/sandbox.py"
  - "robotis_ai_setup/docker/code_runner/runner/supervisor.py"
  - "robotis_ai_setup/docker/code_runner/runner/runner_limits.py"
  - "robotis_ai_setup/docker/code_runner/runner/student_main.py"
  - "robotis_ai_setup/docker/docker-compose.yml"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_errors_de.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_program.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_transport.py"
  - "native/tests/test_spawn_child.py"
  - "native/packaging/stage_base.ps1"
  - "native/spikes/windows/sandbox/winsta.py"
  - "docs/KNOWN-ISSUES.md"
  - "docs/decisions/D-20261223-student-programs-same-desktop.md"
  - "docs/decisions/D-20261224-caught-memory-error.md"
  - "docs/decisions/D-20261224-run-pipe-outside-the-container.md"
---

# native-sandbox

_Spec C, C6-03: the wall around a student's Python and Java on Windows (AppContainer + Job Object), the broker beside it, the one folder of the app a program can read. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

What a program is, how it speaks to the robot and what a fault reads like is `studio-code-runtime.md`; Rule §2's four conditions hold here too.

## The wall

- **There is no weaker sandbox to fall back to.** Before it serves anybody, `Broker.make_ready` runs one Python and one Java program (`self_test.py`) through everything a student's goes through, and both run into the wall: a port the broker listens on and a file it wrote among the user's own, after the broker reached both itself, and an address nobody has (`self_test.FAR`: a time-out there says the packet was let go; loopback and the network beyond are closed by different filters). **The wall is one, and so is the folder**: a hole one language met, or a folder somebody holds, serves nobody; a language that does not start is off by itself. The German sentence for each travels in `ready` and `unavailable` (`self_test.outage`), so it has one home.
- **`unavailable` ends no broker.** It stays and answers each start with the true sentence (`Broker.off`), because the robot side's own word for a missing pipe, `runner_down`, tells the student to restart the environment, which helps against none of the reasons; after a held folder it judges again, so `ready` can follow. Only a broker nobody could reach ends, with `EXIT_UNAVAILABLE`: no pipe, or not Windows. The control pipe is bound first; whoever comes before the verdict hears `busy`, and a `kill` then ends no trial.
- **Nothing weaker takes the container's place.** A restricted token or a job without the container would leave the network and the student's files open, and nothing that needs no administrator closes them.
- **Nothing of the container is kept between two programs, no token and no handle of one** (`run.Run._remove`). What Windows keeps in its kernel for a container (its folder for pipes, `LOCAL\`, and the one for named objects) goes with the last token; kept alive, one program could shut it for every later one. So the run's pipe lies outside (`docs/decisions/D-20261224-run-pipe-outside-the-container.md`), and a start that still meets a shut folder is tried again for two seconds (`START_TRIES`). `fake_sandbox.ContainersFolder` is lost and shut as Windows' is, on every other machine.
- **The container has no capability, ever.** What it refuses to an honest program (`NUL`, the drive's root) is a written residual (`docs/KNOWN-ISSUES.md`), never a reason for a capability.
- **Programs run on the user's own desktop** (owner, `docs/decisions/D-20261223-student-programs-same-desktop.md`): one can find our window. What it may do to one is refused by the job; whether it can cover the app is tried at a screen (`native/tests/tools/sandbox_at_the_screen.py`).
- **`CONTAINER_NAME` (`native/engine/edubotics_proc/sandbox.py`) is one constant and `package_sid()` follows from it alone.** Both, the broker's command line and its exit code are the engine's, because the station needs them and the engine leans on no other root. The installer's one entry, every account's profile and the robot tier's `CODE_PACKAGE_SID` hang on it. A second copy of the name anywhere is a sandbox whose pipe nobody can open.
- **A program is in its job from its creation** (`win_spawn._create`, `PROC_THREAD_ATTRIBUTE_JOB_LIST`), with every limit set before (`win_spawn.Job`); it inherits its three standard handles and the breakpoint pipe by an explicit list. `win_spawn.py` is the second sanctioned process start of the native app; `test_spawn_child.py` names every Win32 call it may use.
- **Closing the job's one handle ends everything in it.** So a broker that dies takes the program along; no second handle to it may exist.
- **The limits are the container's numbers in a Job's words** (`win_limits.py`; `test_sandbox_limits.py` reads the compose file and `runner_limits.py`). The processor share is one processor's worth of the PC, never a percentage of it; what protects the engine's 30 Hz beside it is `BELOW_NORMAL_PRIORITY_CLASS`, and a job fixes the class only: a Python program can still raise a thread of its own above a normal one of the engine's, a Java lesson cannot (`-XX:-UseThreadPriorities`). The JVM's heap and all it takes beside it stay below the job's memory, or a full heap ends in a crash without a word. No breakaway flag, every `JOB_OBJECT_UILIMIT_`.
- **The broker itself runs below normal** (`win_spawn.step_back`): it stands outside every program's job, and an endless output keeps it as busy as the program that writes it. In the container one processor held both.
- **`run.Run._watch` asks the job itself, every `WATCH_EVERY_S`** (`win_spawn.Job.standing`); its messages only make that quicker, because Microsoft guarantees the delivery of none, and of a refused allocation Windows sends one for a program's whole life. Too many processes: ended. **Its own memory needs no look** (`docs/decisions/D-20261224-caught-memory-error.md`): the job refuses what is too much, a program that catches that goes on as in today's container, and why a program ended is said by its launcher, never guessed by the broker: what a job held at most counts what it was refused. Shared memory is counted by no limit, so it is looked at and bounded at the language's own (`win_spawn.Contained.shared`). Below the recorder's floor of free bytes no program starts or goes on (`FREE_FLOOR_BYTES`). The folder: measured, because Windows has no limit for it; a file deleted while it is open has no name to measure, so what the program wrote and the drive lost together are bounded too (`HIDDEN_BYTES`). A watcher that fails ends the program: nothing runs unwatched.

## The one folder a program writes, the one it reads

- **It writes the container's own folder** (`Container.folder`, `…\Packages\<name>\AC`); what Windows opens to EVERY app container of a PC, and a drive without access lists, are written residuals (`docs/KNOWN-ISSUES.md`). `test_sandbox_escape_matrix.py::_is_windows_own` tells the first by the place's access list, never by a list of names one machine showed: a place of ours, of the user's or of nobody's is a hole. Windows points its temp folder there as well. The run's folder lies in it and the WHOLE of it is counted. **Between two programs nothing is tidied up in place** (owner R1: between two students of one Windows account nothing stays): `run_folder.renew` moves the whole package folder, on which no program has a right, to a name nobody can guess, `open_container` has Windows make a new one, and what was moved away is deleted as far as it can be (`throw_away`, a dead broker's too). So a stream of the folder itself, a name Win32 cannot spell or a folder the program locked reaches nobody. What somebody holds open cannot be moved: then the next program does not start and says so (`NOT_CLEAN_DE`). One run per account at a time.
- **The registry key Windows gives a container is taken from it, and every key below it by itself** (`win_acl.take_its_registry`, at every `open_container`): nobody would count or empty them, and the list of a key reaches none below it that is there already (Windows lays an open `Children`).
- **`run_folder.py` works with the user's full rights on what a stranger laid there.** Every path is spelled for the kernel (`spelled`), because the program need not go through Win32, which cuts a last dot off and takes `NUL` for a device. It follows no link and no junction, neither counting nor deleting, asks each file itself for its size (a folder's word for an open file is old), counts hidden streams, and takes an entry that shuts everybody out by replacing its access list one file at a time (`win_acl.let_everybody_in`; a call that hands entries down would follow a junction) BEFORE it touches the read-only mark, which a locked file refuses too. A folder locked against its own owner stays, moved away, until an administrator removes it.
- **It reads `<app>\sandbox\`, which `native/packaging/stage_sandbox.py` makes**: an interpreter of its own, the runner, a linked Java. The base's interpreter is not shared: CPython reads the `._pth` beside `python313.dll` before anything else and `stage_base.ps1`'s names the engine and the app's packages. Nothing with a secret or with the product's code goes into that folder; one inheritable entry (`win_acl.grant_runtime`) opens all of it. `ALL APPLICATION PACKAGES` is never relied on. **Every file of it has to carry that entry, and a file with a PROTECTED list takes nothing from its folder** (JDK's `jar` tool leaves one, so the stage writes the jar itself): the grant looks at every file afterwards, heals one it missed and names one that stays shut, and the broker looks again at every start (`win_acl.first_unshared`).
- **A program of today's lessons runs** (owner 2026-12-23: the whole Java SE; `stage_sandbox.MODULES`). What today's container gives without a word is given on purpose here: English numbers and messages, no screen for Java, `site` (without it there is no `exit()`), the time zones, `sitecustomize.py`, which gives every Python's own pipes the container's place and leaves the robot's pipe its name, the whole library compiled by hash, and a program's names (`run.Run._windows_names`: UTF-8 for a Python it starts itself, a shell for `os.system`, a home, a user that is not the student). `test_sandbox_broker.py::JAVA_AS_TODAY` and `PYTHON_AS_TODAY` hold what was asked of today's container.
- **Java's two launchers run in UTF-8** (`stage_sandbox.speak_utf8`): they read their own path and their command line in the PC's code page, and „Ayşe" or „Łukasz" is part of both. The change costs them the publisher's signature; the signed release signs them.
- **The runner's Java is compiled when the folder is staged, never in the container, and lies there as a jar.** The container may not read the drive's root, and whatever asks Windows for a real path does. So javac sees no class in a FOLDER of its class path (`caseMapCheck` calls `toRealPath` and answers „package … does not exist"), and no `javac` in the container gets a bare `-Xlint` (`output-file-clash`).

## The runner is today's

- **`run.Run` and `broker.Broker` are `supervisor.Run` and `Supervisor` with another platform under them** (`_stage`, `_spawn`, `_kill`, `_remove`, `_spawn_python`, `_spawn_java`, `_compile_java`, `set_breakpoints`). Frames, order of a run, output bounds and the connection that is a run's life live in the runner's files alone; a change there changes both products, and the POSIX half stays byte for byte what the images ship.
- **An end at a limit travels as `kind` on `exited`** (`memory`, `killed`: keys of `code_errors_de.SENTENCES`), with code −9 like every end by force; a program that was refused and never started, as `refused` with code 1. `code_program.py` tells the three in words; today's container sends no `kind`. Exit codes are signed as a program writes them.
- **A breakpoint line is written by one thread of its own**, whole, the newest set only: the pipe can be full, and whoever asks for a breakpoint never waits for the program.
- **`student_main.py` is unchanged on Windows**; `student_start.py` runs before it (handle to descriptor, temp folder to the run's). It is convenience, no part of the wall.
- **A project Windows cannot hold is refused in German before it is written** (`run.name_refusal`: two names that differ in case, a device's name).

## Tests

- `sandbox_rig.rig` gives the same tests a real wall on Windows and `fake_sandbox`'s stand-in elsewhere, so a green run on Linux says nothing about the wall. The wall is judged by the `windows` tests: `test_sandbox_escape_matrix.py` (each row with its control: the same call, by the same account, outside the container; both answers recorded, and only error 5 called a refusal where the wall is an access list), `test_sandbox_next_program.py` (pairs of programs, wherever the first could leave something), `test_sandbox_windows.py`, `test_sandbox_station.py`.
- **A row is green for one reason alone: outside the attempt goes through, and inside Windows gives the very answer this wall gives** (`tools/sandbox_verdict.py::judged`). „It did not work“ is none: in run 51503845431 three rows were green over attempts that never took place. What is neither a hole nor the wall's answer is a skip that says what it met; `test_sandbox_verdict.py` holds every test of the matrix to the judge or to a named proof of its own. A program that leaves something for the next one first finds it itself with the same search, and an attack says of each object that it was shut or refused (`what_it_shut`).
- `test_sandbox_station.py::Station` is the contract with the station. GitHub's machine runs in session 0: its window station admits no container, `granted_window_station` lets the tests' in with every right, so that what is refused all the same is refused by the job, and out again; the product does nothing of the kind. The tests that need a broker there ask for `ready` with an EMPTY message: with any other one a language is off, and nothing else says so. `test_sandbox_windows.py::TOLD_TO_TEACHERS` holds the page teachers get to what Windows does.
