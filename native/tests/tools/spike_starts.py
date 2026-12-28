# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SPIKE, never merged. How long a pupil waits between „Start" and the first line of a Python or Java program, step by step: in a calm PC and
beside a lesson with a video and an update, with the files in memory, after they were put out of it, and right after an installation. The
broker is the product's, in a process of its own (``spike_broker.py``); the robot's end is played here, above the load. And what a program
without an end costs everything else, and how soon „Stopp" ends it.

Every time is of one clock (QueryPerformanceCounter: Python's ``time.monotonic``, Java's ``System.nanoTime``)."""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import threading
import time
import traceback
import types

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import full_pc  # noqa: E402
import sandbox_rig  # noqa: E402
from sandbox_rig import product  # noqa: E402

from edubotics_proc import channel, sandbox, spawn  # noqa: E402
from edubotics_sandbox import win_spawn  # noqa: E402

BELOW = spawn.BELOW_NORMAL
HOW = {"as the product has it": {}, "read at full speed": {"pause": 0.0}, "two processors": {"cpus": 2.0}, "below normal, full speed": {"class": BELOW, "pause": 0.0},
       "below normal": {"class": BELOW}}
FILES = {"python": {"main.py": "import time\nprint('da', time.monotonic(), __import__('os').environ.get('T_OURS'))\nimport robot\nrobot.log('x')\n"},
         "java": {"Main.java": "public class Main {\n  public static void main(String[] a) {\n    System.out.println(\"da \" + System.nanoTime() / 1e9 + \" None\");\n"
                               "    edubotics.Robot.log(\"x\");\n  }\n}\n"}}
OWN = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()))
ASK, DONE = Path(r"C:\ebproof\results\cold.ask"), Path(r"C:\ebproof\results\cold.done")
TOOK: dict = {}                              # the group's name -> the seconds from the press to the pupil's first line


def say(*what) -> None:
    print(*what, flush=True)


# ── the broker, and one program ────────────────────────────────────────────

class Broker:
    def __init__(self, runtime, how: dict) -> None:
        sandbox_rig.granted_window_station()
        self.address = r"\\.\pipe\edubotics-test-" + os.urandom(16).hex()
        self.control, theirs = channel.pair()
        self.marks: list = []
        self.log: list = []
        self.said = threading.Condition()
        self.begun = time.monotonic()
        self.process = spawn.spawn_child(
            [sys.executable, "-X", "utf8", "-I", str(HERE / "spike_broker.py"), json.dumps(how), "--control", str(theirs.number), "--runtime", str(runtime)],
            inherit_handles=[theirs.number], env=dict(os.environ, **{product.code_transport.CONTROL_PIPE_ENV: self.address}))
        theirs.close()
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()
        try:
            ready = self.control.receive(120.0)
            assert ready == {"event": "ready"}, (ready, self.log)
        except BaseException:
            self.process.kill()              # the next one needs the account's one folder
            raise
        self.ready = time.monotonic()

    def _pump(self, stream) -> None:
        for line in stream:
            text = line.decode("utf-8", "replace").rstrip()
            with self.said:
                if text.startswith("MARK "):
                    self.marks.append(json.loads(text[5:]))
                else:
                    self.log.append(text)
                self.said.notify_all()

    def until(self, what: str, since: float) -> float:
        """When the first mark ``what`` after ``since`` was made."""
        end = time.monotonic() + 120.0
        with self.said:
            while (found := next((at for at, name, _ in self.marks if name == what and at >= since), None)) is None:
                assert self.said.wait(end - time.monotonic()), (what, self.log[-20:])
        return found

    def start(self, language: str, files=None) -> "Timed":
        account = types.SimpleNamespace(container=win_spawn.Container(sandbox.package_sid(), ""),
                                        connect=lambda: product.code_transport.connect(self.address, 60.0))
        return Timed(account, files or FILES[language], language)

    def close(self) -> None:
        self.control.send("shutdown")
        self.process.wait(60)
        self.control.close()

    def __enter__(self) -> "Broker":
        return self

    def __exit__(self, *_exc) -> None:
        try:
            self.close()
        finally:
            self.process.kill()
            refused = [more for _, name, more in self.marks if name == "refused"]
            if refused:
                say(f"    !! Windows refused {len(refused)} starts: {refused[:3]}")


class Timed(sandbox_rig.Program):
    greeted = None

    def _note(self, where, what) -> None:
        if where is getattr(self, "calls", None) and self.greeted is None:
            self.greeted = time.monotonic()
        super()._note(where, what)


def scanner_and_disk() -> tuple:
    import psutil

    used = 0.0
    for process in psutil.process_iter(["name"]):
        if process.info["name"] == "MsMpEng.exe":
            with contextlib.suppress(psutil.Error, OSError):
                used += sum(process.cpu_times()[:2])
    return used, psutil.disk_io_counters().read_bytes


def one(broker: Broker, language: str, label: str, files=None) -> dict:
    """One start, told in seconds after the press."""
    before = scanner_and_disk()
    program = broker.start(language, files).wait()
    press = program.started_at
    cleared = broker.until("_remove", press)
    after = scanner_and_disk()
    marks = [(at - press, name, more) for at, name, more in list(broker.marks) if press <= at <= cleared + 1e-6]
    events = [(at - press, event) for at, event in program.events]

    def when(name: str, program: str = ""):
        return next((at for at, each, more in marks if each == name and more.get("program", program) == program), None)
    inside = program.said[0].split() if program.said and program.said[0].startswith("da ") else None
    row = {"asked": when("asked"), "started": next((at for at, event in events if event["ev"] == "started"), None), "laid": when("_stage")}
    if language == "java":
        row.update(javac=when("runs", "javac.exe"), compiled=when("over", "javac.exe"))
    row["runs"] = when("runs", f"{language}.exe")
    if inside and inside[2] != "None":
        row["ours"] = float(inside[2]) - press
    if inside:
        row["first line"] = float(inside[1]) - press
    row["seen"] = next((at for at, event in events if event["ev"] == "stdout"), None)
    row["robot"] = program.greeted and program.greeted - press
    row.update({"over": events[-1][0], "cleared": cleared - press})
    parts = {}
    for at, name, more in marks:
        if "s" in more and at <= (row["seen"] or 1e9):
            parts[name] = parts.get(name, 0.0) + more["s"]
    said = " ".join(f"{name} {at:.3f}" for name, at in row.items() if at is not None)
    say(f"  {label:34} {said} | " + " ".join(f"{name} {s:.3f}" for name, s in parts.items())
        + f" | the scanner's processor {after[0] - before[0]:.2f} s, {(after[1] - before[1]) / 1e6:.1f} MB read from the disk")
    if not inside:
        say(f"    !! {program.story()[:1500]}; errors {program.errors[-5:]}")
    else:
        TOOK.setdefault(label, []).append((row["seen"], row["started"]))
    return row


def series(broker: Broker, label: str, count: int, languages=("python", "java")) -> None:
    for language in languages:
        for _ in range(count):
            one(broker, language, f"{language}, {label}")


# ── the PC ─────────────────────────────────────────────────────────────────

def cold() -> None:
    """As after switching on: no file of the app is in the memory (``run_proof_as_standard_user.ps1`` does it)."""
    DONE.unlink(missing_ok=True)
    ASK.write_text("")
    end = time.monotonic() + 90
    while not DONE.exists():
        assert time.monotonic() < end, "nobody empties the memory"
        time.sleep(0.1)
    time.sleep(1.0)
    say("  the memory:", DONE.read_text())


def seconds(what: str, how):
    began = time.monotonic()
    made = how()
    say(f"  {what}: {time.monotonic() - began:.2f} s")
    return made


def says_when_it_begins(runtime: Path) -> None:
    """``student_start.py`` is our first line in the container."""
    path = runtime / "runner" / "student_start.py"
    text = path.read_text(encoding="utf-8")
    for old, new in (("import msvcrt\n", "import msvcrt\nimport time\n_BEGAN = repr(time.monotonic())\n"),
                     ("os.environ.update(TMPDIR=run_dir", "os.environ.update(T_OURS=_BEGAN, TMPDIR=run_dir")):
        assert text.count(old) == 1
        text = text.replace(old, new)
    path.write_text(text, encoding="utf-8")


def after_switching_on(runtime: Path, beside: str) -> None:
    for language in FILES:
        cold()
        with Broker(runtime, {}) as broker:
            one(broker, language, f"{language}, {beside}, cold, first")
            one(broker, language, f"{language}, {beside}, cold, second")


def warm(runtime: Path, beside: str, count: int) -> None:
    for name in ("as the product has it", "two processors", "below normal"):
        with Broker(runtime, HOW[name]) as broker:
            say(f"  the broker, {beside}, {name}: „ready“ {broker.ready - broker.begun:.2f} s after its start")
            series(broker, f"{beside}, {name}", count)


def again_at_once(runtime: Path) -> None:
    """„Stopp" or the end, and „Start" pressed in the same moment."""
    with Broker(runtime, {}) as broker:
        for number in range(12):
            first = broker.start("python", {"main.py": "print('da')\n" + ("import time\ntime.sleep(60)\n" if number % 2 else "")})
            first.line("da")
            if number % 2:
                stopp(broker, first)
            else:
                first.until(lambda first=first: first.events[-1][1]["ev"] == "exited")
            ended = time.monotonic()
            second = broker.start("python").wait()
            seen = next((at for at, event in second.events if event["ev"] == "stdout"), float("nan"))
            say(f"  after {'a Stopp' if number % 2 else 'the end'}: the next one's first line {seen - ended:.3f} s later {'' if second.said else second.story()[:600]}")
            first.close()


def stopp(broker: Broker, program) -> float:
    """As the robot side sends it, on a connection of its own; „killed" is said once the program is gone."""
    began = time.monotonic()
    conn = product.code_transport.connect(broker.address, 30.0)
    product.supervisor.write_frame(conn, {"ev": "kill", "run_id": program.run_id}, sandbox_rig.BYTES)
    assert product.supervisor.read_frame(conn, sandbox_rig.BYTES, timeout_s=60.0)["ev"] == "killed"
    conn.close()
    return time.monotonic() - began


ENDLESS = {
    "prints long lines": ("python", "print('da')\nwhile True:\n    print('x' * 200)\n"),
    "prints short lines": ("python", "print('da')\nn = 0\nwhile True:\n    n += 1\n    print(n)\n"),
    "prints with no line end": ("python", "print('da')\nwhile True:\n    print('x', end='')\n"),
    "prints its errors": ("python", "import traceback\nprint('da')\nwhile True:\n    try:\n        1 / 0\n    except ZeroDivisionError:\n        traceback.print_exc()\n"),
    "counts": ("python", "print('da')\nwhile True:\n    pass\n"),
    "prints, in Java": ("java", "public class Main {\n  public static void main(String[] a) {\n    System.out.println(\"da\");\n    for (int n = 0; ; n++) {\n"
                                "      System.out.println(n);\n    }\n  }\n}\n"),
}


def without_an_end(runtime: Path, beside: str, names=tuple(HOW)) -> None:
    """How late a 30 Hz clock comes beside each, at the class the robot's programs have and at an ordinary one, and how soon „Stopp" ends it."""
    import psutil

    def clock() -> str:
        said = []
        for own, words in ((psutil.HIGH_PRIORITY_CLASS, "high"), (psutil.NORMAL_PRIORITY_CLASS, "normal")):
            psutil.Process().nice(own)
            late = sandbox_rig.lateness_ms(4.0)
            said.append(f"at {words} p99 {late[int(len(late) * 0.99)]:7.2f} worst {late[-1]:7.2f}")
        psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)
        return " ms, ".join(said) + " ms"
    say(f"  {beside}, no program: the clock {clock()}")
    for name in names:
        with Broker(runtime, HOW[name]) as broker:
            for kind, (language, text) in ENDLESS.items():
                took = []
                for number in range(3):
                    program = broker.start(language, {"main.py" if language == "python" else "Main.java": text})
                    program.line("da")
                    time.sleep(1.0)
                    if number == 0:
                        late = clock()
                    took.append(stopp(broker, program))
                    program.close()
                    broker.until("_remove", program.started_at)
                say(f"  {beside}, {name:26} {kind:24} the clock {late}; „Stopp“ after " + " ".join(f"{each:.2f}" for each in took) + " s")


def much_printed(runtime: Path) -> None:
    """What a program that has an end pays for it."""
    for name in ("as the product has it", "read at full speed"):
        with Broker(runtime, HOW[name]) as broker:
            for lines in (400, 5_000, 100_000):
                program = broker.start("python", {"main.py": f"import time\nbegan = time.monotonic()\nfor n in range({lines}):\n    print(n)\n"
                                                             "import robot\nrobot.log(time.monotonic() - began)\n"}).wait()
                say(f"  {name}: {lines} lines in {next((a[0] for m, a in program.calls if m == 'log'), 'no word')} s, {len(program.said)} shown")


def main() -> int:
    import psutil

    red = []
    psutil.Process().nice(psutil.HIGH_PRIORITY_CLASS)        # whoever measures is no program of this PC
    say(f"{psutil.cpu_count()} processors, {psutil.virtual_memory().total / 1e9:.0f} GB, Python {sys.version.split()[0]}")
    runtime = seconds("the sandbox's folder staged and shared, Java downloaded", sandbox_rig.granted_runtime)
    says_when_it_begins(runtime)
    folder = Path(tempfile.mkdtemp())

    def group(name: str, how) -> None:
        began = time.monotonic()
        say(f"\n== {name}")
        try:
            how()
        except Exception:   # noqa: BLE001 - the next group measures all the same
            red.append(name)
            say(traceback.format_exc())
        say(f"   ({time.monotonic() - began:.0f} s)")

    group("calm", lambda: warm(runtime, "calm", 5))
    group("calm, right after switching on", lambda: after_switching_on(runtime, "calm"))
    group("one after the other", lambda: again_at_once(runtime))
    group("a lot of lines", lambda: much_printed(runtime))
    group("calm, programs without an end", lambda: without_an_end(runtime, "calm", ("as the product has it",)))

    def beside_a_lesson() -> None:
        beside = full_pc.Beside(folder)
        try:
            beside.turns("lesson")
            time.sleep(3.0)
            beside.marks()
            group("beside a lesson: a start", lambda: warm(runtime, "busy", 5))
            say("  " + "\n  ".join(beside.worked()))
            group("beside a lesson: right after switching on", lambda: after_switching_on(runtime, "busy"))
            group("beside a lesson: programs without an end", lambda: without_an_end(runtime, "busy"))
        finally:
            beside.close()
    group("beside a lesson", beside_a_lesson)
    say("\n== from the press to the pupil's first line, in seconds: the median and the worst; and to „started“ at worst")
    for label, took in TOOK.items():
        lines = [each for each, _ in took]
        say(f"  {label:58} {statistics.median(lines):7.2f} {max(lines):7.2f}   {max(at for _, at in took):6.2f}   ({len(took)})")
    shutil.rmtree(folder, ignore_errors=True)
    say("\nred: " + ", ".join(red) if red else "\nevery group ran")
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main())
