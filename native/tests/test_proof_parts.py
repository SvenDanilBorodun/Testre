# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The parts of the native proof (``tools/proof_parts.py``) are the whole of it: every test runs in exactly one, on each system.

What the workflow does with them, ``robotis_ai_setup/tests/test_native_proof_workflow.py`` holds."""

from __future__ import annotations

import collections
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "tests" / "tools"), str(REPO / "native" / "protocol")]
import proof_parts  # noqa: E402
import reference_paths  # noqa: E402

ROOTS = {"native": REPO / "native" / "tests", "server": REPO / reference_paths.SERVER_PACKAGE_PARENT / "test"}
SPLIT = [(leg, suite) for leg in ("linux", "win32") for suite in proof_parts.table(leg)]
COLLECT_S = 600.0            # 12 s on a workstation for the longest, the server suite


@pytest.mark.depsfree
@pytest.mark.parametrize("leg, suite", SPLIT)
def test_every_file_is_dealt_to_one_part_and_all_have_as_much_to_do(leg, suite):
    files, of = proof_parts.files_of(ROOTS[suite]), proof_parts.table(leg)[suite]
    dealt = proof_parts.deal(files, of)
    assert sorted(dealt) == files and len(files) > 100
    assert set(dealt.values()) == set(range(1, of["parts"] + 1))
    full = collections.Counter({1: of.get("beside_the_first_s", 0)})
    for file, number in dealt.items():
        full[number] += of["files"].get(file, proof_parts.UNLISTED_S)
    assert max(full.values()) - min(full.values()) <= 0.05 * sum(full.values()) / of["parts"], full


@pytest.mark.depsfree
def test_a_file_is_dealt_whatever_the_table_knows_of_it():
    dice = random.Random(5)
    for _ in range(300):
        files = [f"{'smokes/' * dice.randrange(2)}test_{number}.py" for number in range(dice.randrange(1, 60))]
        of = {"parts": dice.randrange(1, 6), "beside_the_first_s": dice.choice((0, 400)),
              "files": {file: dice.randrange(1, 500) for file in (*files, "test_gone.py") if dice.random() < 0.6}}
        dealt = proof_parts.deal(dice.sample(files, len(files)), of)
        assert sorted(dealt) == sorted(files) and set(dealt.values()) <= set(range(1, of["parts"] + 1))
        assert dealt == proof_parts.deal(files, of), "every worker of a run and every machine deals alike"


def collected(root: Path, *options: str) -> list:
    """The tests pytest would run, as the proof calls it."""
    done = subprocess.run([sys.executable, "-m", "pytest", root.name if root.name == "test" else "native/tests", "--collect-only", "-q",
                           "-p", "no:cacheprovider", *options], cwd=root.parent if root.name == "test" else REPO, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env={**os.environ, "EDUBOTICS_NATIVE_STACK": "1"}, timeout=COLLECT_S)
    assert done.returncode == 0, (options, done.stdout[-3000:], done.stderr[-2000:])
    return [line for line in done.stdout.splitlines() if "::" in line]


@pytest.mark.depsfree
def test_a_workstation_runs_any_part_there_is(monkeypatch):
    """Whoever looks for the cause of a red ``server-2`` runs it at home: Linux' parts, and Windows' of what Linux runs whole."""
    monkeypatch.setattr(sys, "platform", "darwin")
    assert set(proof_parts.names(sys.platform)) == {name for leg in ("linux", "win32") for name in proof_parts.names(leg)}
    part = proof_parts.Part(ROOTS["server"], "server", "server-2")
    dealt = proof_parts.deal(proof_parts.files_of(ROOTS["server"]), proof_parts.table("win32")["server"])
    assert [file for file in dealt if part.has(file)] == [file for file, number in dealt.items() if number == 2]


@pytest.mark.stack
@pytest.mark.parametrize("suite", [pytest.param(suite, id=f"{suite} of {leg}", marks=pytest.mark.skipif(
    (leg == "win32") is not (sys.platform == "win32"), reason="that system's own machines collect its parts")) for leg, suite in SPLIT])
def test_the_parts_together_are_the_whole_collection(suite, record_property):
    """Of this very system: what is a test here depends on its markers, its imports and its registry of skips."""
    parts = [name for name in proof_parts.names(sys.platform) if name.startswith(f"{suite}-")]
    with ThreadPoolExecutor(2) as pool:
        whole, *each = pool.map(lambda options: collected(ROOTS[suite], *options), [(), *((f"--proof-part={name}",) for name in parts)])
    record_property("tests", str([len(whole), *map(len, each)]))
    assert len(whole) > 3000 and all(each)
    assert collections.Counter(test for part in each for test in part) == collections.Counter(whole)


@pytest.fixture
def small(tmp_path):
    """A root with the option, as both conftests have it, and three files the table has never seen."""
    (tmp_path / "conftest.py").write_text(
        f"import sys; sys.path.insert(0, {str(Path(proof_parts.__file__).parent)!r})\nfrom pathlib import Path\nimport proof_parts\n"
        "def pytest_addoption(parser): parser.addoption('--proof-part')\n"
        "def pytest_configure(config):\n    if config.getoption('--proof-part'):\n"
        "        config.pluginmanager.register(proof_parts.Part(Path(__file__).parent, 'native', config.getoption('--proof-part')))\n", "utf-8")
    (tmp_path / "below").mkdir()
    for file in ("test_one.py", "test_two.py", "below/test_three.py"):
        (tmp_path / file).write_text(f"def test_it(): open({str(tmp_path / 'ran')!r}, 'a').write({file!r} + ' ')\n", "utf-8")

    def run(*arguments):
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), *arguments],
                              cwd=tmp_path, capture_output=True, text=True, timeout=COLLECT_S)
        ran = tmp_path / "ran"
        files = ran.read_text().split() if ran.exists() else []
        ran.unlink(missing_ok=True)
        return done.returncode, files, done.stdout + done.stderr
    return run


@pytest.mark.depsfree
def test_a_run_of_a_part_runs_its_files_and_a_file_that_is_named_runs_in_every_part(small, tmp_path):
    names = [name for name in proof_parts.names(sys.platform) if name.startswith("native-")]
    ran = [small(str(tmp_path), f"--proof-part={name}")[1] for name in names]
    assert sorted(file for part in ran for file in part) == ["below/test_three.py", "test_one.py", "test_two.py"] and max(map(len, ran)) < 3
    for name in names:                       # what a spike does: it names what it wants to see
        code, files, output = small(str(tmp_path / "below" / "test_three.py"), f"--proof-part={name}")
        assert (code, files) == (0, ["below/test_three.py"]), output
    code, files, output = small(str(tmp_path), "--proof-part=server-1")
    assert code == 4 and files == [] and f"the parts of this root are {', '.join(names)}" in output, "it runs nothing of another"


@pytest.mark.depsfree
def test_the_table_takes_the_worst_of_the_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(proof_parts, "TIMES", tmp_path / "times.json")
    proof_parts.TIMES.write_text('{"linux": {"native": {"parts": 2, "files": {"test_old.py": 9}}}, "win32": {"server": {"parts": 2, "files": {}}}}')

    def report(run, artifact, name, cases):
        folder = tmp_path / run / artifact
        folder.mkdir(parents=True)
        (folder / name).write_text("<testsuites><testsuite>" + "".join(
            f'<testcase classname="{classname}" name="{test}" time="{seconds}"/>' for classname, test, seconds in cases) + "</testsuite></testsuites>")
    report("1", "native-proof-linux-native-1", "native.xml", [("native.tests.smokes.test_a.TestIt", "test_x", 30), ("native.tests.smokes.test_a", "test_y", 11.6)])
    report("1", "native-proof-linux-native-2", "native.xml", [("native.tests.test_b", "test_x", 7), ("", "native.tests.test_none", 0)])
    report("1", "native-proof-linux-native-2b", "fence.xml", [("native.tests.fence.test_c", "test_x", 99)])
    report("2", "native-proof-linux-native-1", "native.xml", [("native.tests.smokes.test_a", "test_x", 8), ("native.tests.test_b", "test_x", 60)])
    report("2", "native-proof-windows-server-2", "server.xml", [("test.test_a", "test_x[a.b]", 12), ("test.b_test.TestIt", "test_y", 6)])
    assert proof_parts.main([str(tmp_path / "1"), str(tmp_path / "2")]) == 0
    assert proof_parts.table("linux")["native"]["files"] == {"smokes/test_a.py": 42, "test_b.py": 60}
    assert proof_parts.table("win32")["server"]["files"] == {"b_test.py": 6, "test_a.py": 12}
