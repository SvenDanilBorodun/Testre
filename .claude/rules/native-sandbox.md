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
  - "native/tests/test_installed_app.py"
  - "native/engine/edubotics_proc/sandbox.py"
  - "native/host/edubotics_host/selftest.py"
  - "native/packaging/installer/native_setup.iss"
  - "robotis_ai_setup/docker/code_runner/runner/supervisor.py"
  - "robotis_ai_setup/docker/code_runner/runner/runner_limits.py"
  - "robotis_ai_setup/docker/code_runner/runner/student_main.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_errors_de.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_program.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/code_transport.py"
  - "native/tests/test_spawn_child.py"
  - "native/tests/conftest.py"
  - "native/tests/tools/whose_threads.py"
  - "native/packaging/stage_base.ps1"
  - "native/spikes/windows/sandbox/winsta.py"
  - "docs/KNOWN-ISSUES.md"
  - "docs/decisions/D-20261223-student-programs-same-desktop.md"
  - "docs/decisions/D-20261224-caught-memory-error.md"
  - "docs/decisions/D-20261224-run-pipe-outside-the-container.md"
  - "docs/decisions/D-20261228-nothing-is-tried-before-a-program.md"
  - "docs/decisions/D-20261228-a-slim-room-for-programs.md"
---

# native-sandbox

_Spec C, C6-03: the room a student's Python and Java runs in on Windows (AppContainer + Job Object), the broker beside it, the folder a program needs and what else of the app it can read. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

What a program is, how it speaks to the robot and what a fault reads like is `studio-code-runtime.md`; Rule §2's four conditions hold here too.

**What it is for** (owner, 2026-12-28: „very short and simple, not over-engineered“): a mistake or a copied program deletes and sends no recording and reaches no network, one pupil's leftovers never reach the next, „Stopp“ ends everything at once, the robot is reached through the checked door only, and its 30 Hz go on. Every mechanism here serves one of these. A new one says which, and how a class of 13-year-olds meets the case; what only a deliberate attack meets is a line in `docs/KNOWN-ISSUES.md`.

## Press, and the program runs

- **Nothing is tried before a program, and no run looks at the wall** (owner, `D-20261228-nothing-is-tried-before-a-program.md`). The broker serves as soon as its pipe is there. A look in every run would cost a second: Windows drops a contained program's word to the PC's own ports, it does not refuse it. That the wall stands is shown by the Windows tests for each version, and on each PC by the installer's check and „EduBotics prüfen“ (`self_test.py`, started by `native/host/edubotics_host/selftest.py::programs`, never by the broker).
- **Nothing starts without the whole room** (`run.Run`): whatever is missing is told in `_why`, and `_spawn` starts nothing then. The container and the job are attributes of the process's creation, so there is no process without them. `test_sandbox_room.py` takes each part away in turn, in both languages. There is no weaker room to fall back to, and none may be added: a restricted token or a job alone would leave the network and the student's files open.
- **The pupil reads one sentence for all that is the PC's** (`texts_de.NOT_HERE_DE`: not his program, once more, then the teacher); the reason is in the log. It also stands for a program Windows' loader ended before its first line (`NEVER_BEGAN`; 0xC00000FD is no such code: a recursion too deep is his own) and for a compile error that names no file of his (javac could not read something of its own). `unavailable` on the control channel is said once, where the PC gives no container, for the System page.
- **„started“ is said before the folder is touched** (`Broker._claim_slot`): the robot side waits `CODE_CONTROL_TIMEOUT_S` for the word and says „bitte die Umgebung neu starten“ without it.
- **The room for the next program is made at the last one's end** (`Run._remove`, `Broker.make_room`), while nobody waits; a press makes it only where that failed. What was left is deleted after the next one may start (`Run.execute`).
- **An endless `print` keeps nobody busy** (`Run._on_drop`): behind lines nobody is shown the reader takes a breath and the program waits with its next line. At full speed the reading took a processor beside the program's own, and on a full PC a clock among the ordinary programs came 170 to 240 ms late (run 52284377286).

## The wall

- **Nothing of the container is kept between two programs, no token and no handle of one** (`Run._remove`). What Windows keeps in its kernel for a container (its folder for pipes, `LOCAL\`, and the one for named objects) goes with the last token. So the run's pipe lies outside (`D-20261224-run-pipe-outside-the-container.md`). `fake_sandbox.ContainersFolder` is lost and shut as Windows' is, on every other machine.
- **The container has no capability, ever.** What it refuses to an honest program (`NUL`, the drive's root, Python's own pipes) is a written residual (`docs/KNOWN-ISSUES.md`), never a reason for a capability.
- **The network is refused by Windows' filters and not by the token**: they are the one part that can be missing without a start failing, where somebody has switched Windows' firewall SERVICE off (its profiles do not matter). Written down, nothing is built for it (`D-20261228-a-slim-room-for-programs.md`); files and the robot stay shut.
- **Programs run on the user's own desktop** (owner, `D-20261223-student-programs-same-desktop.md`): one can find our window. What it may do to one is refused by the job; whether it can cover the app is tried at a screen on the bench's evening (`sandbox_at_the_screen.py`, a person's tool, which goes after that).
- **`CONTAINER_NAME` (`native/engine/edubotics_proc/sandbox.py`) is one constant and `package_sid()` follows from it alone.** Both and the broker's command line are the engine's, because the station needs them and the engine leans on no other root. The installer's one entry, every account's profile and the robot tier's `CODE_PACKAGE_SID` hang on it. A second copy of the name anywhere is a sandbox whose pipe nobody can open.
- **A program is in its job from its creation** (`win_spawn._create`, `PROC_THREAD_ATTRIBUTE_JOB_LIST`), with every limit set before (`win_spawn.Job`: one that misses a limit is no job); it inherits its three standard handles and the breakpoint pipe by an explicit list. `win_spawn.py` is the second sanctioned process start of the native app; `test_spawn_child.py` names every Win32 call it may use.
- **Closing the job's one handle ends everything in it.** So a broker that dies takes the program along; no second handle to it may exist.
- **The limits are the container's numbers in a Job's words** (`win_limits.py`; `test_sandbox_limits.py` reads the compose file and `runner_limits.py`), and Windows holds a program to them: memory, 32 processes, one processor's worth of the PC (never a percentage of it), no breakaway, every `JOB_OBJECT_UILIMIT_`. The JVM's heap and all it takes beside it stay below the job's memory, or a full heap ends in a crash without a word. A program that catches its memory error goes on (`D-20261224-caught-memory-error.md`). Memory that programs share is counted by nobody.
- **Broker and programs stand in the normal class**, among the PC's other programs: what holds the arm and what the student sees go first (`native-station-supervisor.md`). Below normal, where they stood while the engine was normal itself, a start beside a lesson took twice as long. The job fixes the class; a Java lesson gets no higher thread either (`-XX:-UseThreadPriorities`).
- **The disk is the one thing Windows bounds for nobody** (`Run._watch`): what the job wrote AND the drive lost is the program's, wherever it lies; each alone would be its printing, or somebody else's download. Above `WRITTEN_BYTES`, or below the recorder's floor of free bytes, it is ended with a sentence.

## The one folder a program writes, the one it needs

- **It writes the container's own folder** (`…\Packages\<name>\AC`); what Windows opens to EVERY app container of a PC, and a drive without access lists, where no wall holds and which the owner has accepted, are written residuals (`docs/KNOWN-ISSUES.md`). **Between two programs nothing is tidied up in place** (owner R1: between two students of one Windows account nothing stays): `run_folder.renew` moves the whole package folder, on which no program has a right, to a name nobody can guess, and `open_container` has Windows make a new one, **its two places in the user's registry with it** (`test_sandbox_next_program.py` leaves a note in each). So whatever a program hid or locked reaches nobody, and nobody has to find it: what `throw_away` cannot delete stays out of reach. `DeleteAppContainerProfile` is no substitute: Microsoft does not promise that it removes all. What somebody holds open cannot be moved: then the next program does not start and says so (`NOT_CLEAN_DE`). One run per account at a time.
- **What it needs is `<app>\sandbox\`, and in an installation for one account it reads no other folder of the app.** Under Program Files Windows itself opens every folder to every container, so in one for the whole PC a program reads the app's own files too: nothing secret and nothing of a pupil may ever lie there. What an account wrote, its browser's session and the robot's folder are shut in both (`test_installed_app.py::test_a_pupils_program_reads_nothing_of_a_pupil`). The folder is what `native/packaging/stage_sandbox.py` makes: an interpreter of its own, the runner, a linked Java. The base's interpreter is not shared: CPython reads the `._pth` beside `python313.dll` before anything else and `stage_base.ps1`'s names the engine and the app's packages. Nothing with a secret or with the product's code goes into that folder.
- **Both installers let the container into it, once, by `win_acl.py` (Windows' `icacls`, one inheritable entry), and nobody looks again.** `ALL APPLICATION PACKAGES` is never relied on. A file with a PROTECTED list takes nothing from its folder (JDK's `jar` tool leaves one, so the stage writes the jar itself). A test that starts the real broker takes `sandbox_rig.granted_runtime`.
- **A program of today's lessons runs** (owner 2026-12-23: the whole Java SE; `stage_sandbox.MODULES`), with one exception: Python's own processes, `multiprocessing`'s queues and pools and asyncio's, whose pipes a container may not make (`D-20261228-a-slim-room-for-programs.md`; threads and `subprocess` work). What today's container gives without a word is given on purpose here: English numbers and messages, no screen for Java, `site` (without it there is no `exit()`), the time zones, the whole library compiled by hash, and a program's names (`run.Run._windows_names`: UTF-8 for a Python it starts itself, a shell for `os.system`, a home, a user that is not the student). `test_sandbox_broker.py::JAVA_AS_TODAY` and `PYTHON_AS_TODAY` hold what was asked of today's container.
- **Java's two launchers run in UTF-8** (`stage_sandbox.speak_utf8`): they read their own path and their command line in the PC's code page, and „Ayşe" or „Łukasz" is part of both. The change costs them the publisher's signature; the signed release signs them.
- **The runner's Java is compiled when the folder is staged, never in the container, and lies there as a jar.** The container may not read the drive's root, and whatever asks Windows for a real path does. So javac sees no class in a FOLDER of its class path (`caseMapCheck` calls `toRealPath` and answers „package … does not exist"), and no `javac` in the container gets a bare `-Xlint` (`output-file-clash`).

## The runner is today's

- **`run.Run` and `broker.Broker` are `supervisor.Run` and `Supervisor` with another platform under them** (`_stage`, `_spawn`, `_kill`, `_remove`, `_spawn_python`, `_spawn_java`, `_compile_java`). Frames, order of a run, output bounds, turns, breakpoints and the connection that is a run's life live in the runner's files alone; a change there changes both products, and the POSIX half stays byte for byte what the images ship.
- **An end of ours travels as `kind` on `exited`**: `killed` (the disk) with code −9, `refused` (never started) with code 1, both keys of `code_errors_de.SENTENCES`; `code_program.py` tells them in words, today's container sends no `kind`. Exit codes are signed as a program writes them.
- **A program that reads no breakpoints blocks whoever writes one**, never the „Stopp“: the end of the connection that started it ends it too.
- **`student_main.py` is unchanged on Windows**; `student_start.py` runs before it (handle to descriptor, temp folder to the run's). It is convenience, no part of the wall.

## Tests

- `sandbox_rig.rig` gives the same tests a real wall on Windows and `fake_sandbox`'s stand-in elsewhere, so a green run on Linux says nothing about the wall. The wall is judged by the `windows` tests: `test_sandbox_escape_matrix.py` (each row with its control: the same call, by the same account, outside the container; both answers recorded, and only error 5 called a refusal where the wall is an access list), `test_sandbox_next_program.py` (pairs of programs), `test_sandbox_windows.py`, `test_sandbox_station.py`.
- **A row is green for one reason alone: outside the attempt goes through, and inside Windows gives the very answer this wall gives** (`tools/sandbox_verdict.py::judged`). „It did not work“ is none: in run 51503845431 three rows were green over attempts that never took place. What is neither a hole nor the wall's answer is a skip that says what it met; `test_sandbox_verdict.py` holds every test of the matrix to the judge or to a named proof of its own. **What a machine happens to have decides no colour**: each kind of drive is a row of its own, and a gap nobody has answered for is `xfail(strict=True, raises=Hole)`. **One the owner has accepted is never dressed as a wall** (`tools/sandbox_verdict.py::open_by_decision`; today a drive without access lists): green says that the program DOES get through, the row's name says so too, its text names the decision, and it is red the day it is not so. A program that leaves something for the next one first finds it itself with the same search.
- **An error in any of its threads turns a test red** (`native/tests/conftest.py`, for every file; in `test_sandbox_*.py` a `SystemExit` too): the broker serves each program in a thread of its own, and a stand-in that fails or asserts there was heard by nobody. **A thread belongs to the test or the fixture it began in** (`native/tests/tools/whose_threads.py`). A test that means such an error says so itself, for the one thread (`filterwarnings`, the pattern stands in the conftest).
- `test_sandbox_station.py::Station` is the contract with the station. GitHub's machine runs in session 0: its window station admits no container, `granted_window_station` lets the tests' in with every right, so that what is refused all the same is refused by the job, and out again; the product does nothing of the kind. `test_sandbox_windows.py::TOLD_TO_TEACHERS` holds the page teachers get to what Windows does.
