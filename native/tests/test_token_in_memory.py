# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A student's Hugging Face token in the running app lies in no file, no line, no command line and no environment
(spec C, C5-06).

One story on the real robot tier, started by its real command line as the station starts it, with its real children -
the Daten sidecar, the download worker, the Hugging Face worker with ``hf_xet`` - and a page on its rosbridge wire. The
Hub is one on 127.0.0.1 (``loopback_hub.py``): it answers 401 to whoever does not say who he is. The student hands over
the token sealed, looks at the private dataset, fetches it, edits it, uploads it; a transfer fails; the student signs
out in the middle of an upload, whose worker is then killed; another one signs in and out during a download; the tier
stops and starts again. All along a watcher reads the command line and the environment of every process the tier has,
and afterwards every file the app could write is read.
"""

from __future__ import annotations

import asyncio
import contextlib
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import types

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SERVER = REPO / "physical_ai_tools" / "physical_ai_server"
sys.path.insert(0, str(REPO / "native" / "engine"))
sys.path.insert(0, str(HERE / "differential"))
from test_robot_tier_boot import SECRET, Tier, is_daten_port, product_python, tier_environment  # noqa: E402,F401
import rosbridge_transcript as transcript  # noqa: E402

DATASET = "lena-schmidt/v1_studio_wuerfel"
STEP_S = 120.0          # the longest step, the first upload, took 6 s on a workstation
# A sign-out took 0.3 s to end a download and 1.5 s to follow a worker's end, which the node looks for twice a second
# and the token's state once; Windows gives a killed process's lock back in its own time.
SOON_S = 10.0
LOOK_S = 0.05
KINDS = {"the tier": "edubotics_robot --control", "the sidecar": "edubotics_robot.sidecar",
         "the download worker": "daten.download_worker", "the Hugging Face worker": "spawn_main"}


class Watcher:
    """Reads what any program of the same account may read of the tier's processes, all the time."""

    def __init__(self, pid: int, tokens) -> None:
        import psutil
        self.seen, self.leaks = set(), []
        self._over = threading.Event()
        self._tokens, self._tier = tokens, psutil.Process(pid)
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def _watch(self) -> None:
        import psutil
        while not self._over.wait(LOOK_S):
            with contextlib.suppress(psutil.Error):
                for process in [self._tier, *self._tier.children(recursive=True)]:
                    with contextlib.suppress(psutil.Error, OSError):
                        command, environment = " ".join(process.cmdline()), process.environ()
                        if not environment:               # it is just starting: nothing to read yet
                            continue
                        kinds = [kind for kind, mark in KINDS.items() if mark in command]
                        self.seen.update((kind, environment.get("HF_HUB_DISABLE_IMPLICIT_TOKEN")) for kind in kinds)
                        text = command + json.dumps(environment)
                        self.leaks += [(kinds or command[:80], token[:4]) for token in self._tokens if token in text]

    def end(self) -> None:
        self._over.set()
        self._thread.join(STEP_S)


class Page:
    """The student's page: the tier's rosbridge wire and the sidecar's HTTP, as the station's front passes them on."""

    def __init__(self, tier) -> None:
        self._loop = asyncio.new_event_loop()
        self._tier = tier
        ready = next(e for e in tier.events if e["event"] == "ready")
        self._target = transcript.Target.subset(ready["internal_port"], SECRET)
        self._link = self._do(self._open())

    def _do(self, work):
        return self._loop.run_until_complete(asyncio.wait_for(work, STEP_S))

    async def _open(self):
        import aiohttp
        self._session = aiohttp.ClientSession()
        link = await transcript.Link.open(self._session, self._target)
        for topic, kind in (("/edubotics/hf_token_state", "std_msgs/msg/String"),
                            ("/edubotics/daten_state", "std_msgs/msg/String"),
                            ("/huggingface/status", "physical_ai_interfaces/msg/HFOperationStatus")):
            await link.send({"op": "subscribe", "topic": topic, "type": kind})
        return link

    def call(self, service: str, args: dict) -> dict:
        reply = self._do(self._link.call(service, args, wait_s=STEP_S))
        assert reply is not None and reply["frame"]["result"], (service, reply)
        return reply["frame"]["values"]

    def until(self, topic: str, wanted, since: int = 0):
        """The first message of ``topic`` that ``wanted`` accepts, among what came from ``since`` on."""
        def message(frame):
            data = frame["msg"].get("data")
            return json.loads(data) if data is not None else frame["msg"]
        entry = self._do(self._link.until(lambda f: f.get("op") == "publish" and f.get("topic") == topic
                                          and wanted(message(f)), STEP_S, since=since))
        assert entry is not None, f"{topic}: {[f for f in self._link.frames if f.get('frame', {}).get('topic') == topic][-3:]}"
        return message(entry["frame"])

    def now(self) -> int:
        """A mark for ``until(since=)``: what arrives from here on (the loop runs only while something waits)."""
        self._do(asyncio.sleep(0.05))
        return len(self._link.frames)

    def token_is(self, present: bool, since: int, within: float = STEP_S) -> dict:
        began = time.monotonic()
        state = self.until("/edubotics/hf_token_state", lambda s: s["present"] is present, since)
        assert time.monotonic() - began <= within
        return state

    def hand_over(self, token: str) -> dict:
        """As the page does it: sealed for the key the robot shows."""
        from physical_ai_server.data_processing import hf_token_crypto
        key = self.until("/edubotics/hf_token_state", lambda s: s["accepts"])
        return self.call("/register_hf_user", {"token": hf_token_crypto.encrypt_for_tests(
            key["pub"], key["kid"], token)})

    def daten(self, action: str, **args) -> dict:
        answer = self.call("/daten/command", {"action": action, "args_json": json.dumps(args)})
        assert answer["success"], (action, answer)
        return json.loads(answer["result_json"])

    def ends(self, job_id: str) -> dict:
        def done(state):
            return [j for j in state["jobs"] if j["job_id"] == job_id and j["state"] != "running"]
        return done(self.until("/edubotics/daten_state", done))[0]

    def library(self) -> dict:
        """What the sidecar shows of the Hub, asked as whoever it thinks is signed in."""
        with contextlib.suppress(EOFError):
            while (event := self._tier.parent.receive(0)) is not None:
                self._tier.events.append(event)
        port = [e["port"] for e in self._tier.events if is_daten_port(e)][-1]
        token = self.daten("link", library=True, datasets=[])["library_token"]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=STEP_S)
        try:
            conn.request("GET", f"/daten-api/v1/lib/{token}/library?ns=lena-schmidt&hub=1",
                         headers={"X-EduBotics-Internal": SECRET})
            return json.loads(conn.getresponse().read())
        finally:
            conn.close()

    def close(self) -> None:
        self._do(self._link.close())
        self._do(self._session.close())
        self._loop.close()


def _workers(tier) -> list:
    import psutil
    found = []
    for process in psutil.Process(tier.process.pid).children(recursive=True):
        with contextlib.suppress(psutil.Error):
            found += [process] if "spawn_main" in " ".join(process.cmdline()) else []
    return found


def _rested(tier) -> None:
    """Until the idle Hugging Face worker has been shut down, so that the next one is the only one."""
    end = time.monotonic() + STEP_S
    while _workers(tier) and time.monotonic() < end:
        time.sleep(LOOK_S)


@pytest.fixture(scope="module")
def read_cache():
    """The station gives LeRobot a short folder to read through (``robot_env.READ_CACHE``): its whole path comes a second time in
    a lock's name, which Windows' 259 characters would not hold below a test's own long folder."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        yield Path(folder)


@pytest.fixture(scope="module")
def story(tmp_path_factory, product_python, read_cache):  # noqa: F811
    """The story of the module docstring; what the tests judge."""
    sys.path[:0] = [str(SERVER), str(SERVER / "test")]
    import loopback_hub
    from loopback_hub import LENA, MAX
    from test_v3_surgery_layout import build_real_dataset

    base = tmp_path_factory.mktemp("token")
    app = base / "app"                                   # the user root: everything the app may write
    for name in ("run/robot-key", "temp", "hf", "datasets", "hub", "storage"):
        (base / name if name in ("hub", "storage") else app / name).mkdir(parents=True)
    (app / "hf" / "token").write_text(MAX, encoding="utf-8")       # left behind by some `hf auth login`
    environment = tier_environment(app, TMPDIR=str(app / "temp"), TEMP=str(app / "temp"), TMP=str(app / "temp"),
                                   HF_DATASETS_CACHE=str(read_cache))
    told = types.SimpleNamespace(app=app, read_cache=read_cache, LENA=LENA, MAX=MAX, holding=loopback_hub.names_holding, answers={},
                                 python=product_python, environment=environment)
    with loopback_hub.server(base / "hub") as hub:
        told.hub = hub
        environment["HF_ENDPOINT"] = hub.endpoint
        environment.pop("HF_HUB_OFFLINE", None)
        if sys.platform == "win32":                      # hf_xet's own store in a folder is unproven there
            environment["HF_HUB_DISABLE_XET"] = "1"
        else:
            hub.xet_cas, hub.xet_files = f"local://{base / 'storage'}", app / "datasets"
        source = build_real_dataset(base / "source", sessions=((20, 21, 22),))
        head = hub.store.put_tree(DATASET, source, private=True, robot_type="v1_studio")
        tier = Tier(app, env=environment, python=product_python)
        watcher = page = None
        try:
            tier.wait_ready()
            watcher = Watcher(tier.process.pid, (LENA, MAX))
            page = Page(tier)
            told.before = page.token_is(False, 0)
            told.library_before = page.library()["hub"]["state"]
            told.answers["set"] = page.hand_over(LENA)

            hub.requests.clear()
            seen = page.library()["hub"]
            told.library = (seen["state"], seen["account"], [e["id"] for e in seen["entries"]])
            job = page.daten("download", repo_id=DATASET, revision=head, target=DATASET, mode="new")["job_id"]
            told.download = page.ends(job)

            digest = page.library()["local"][0]["meta_digest"]
            job = page.daten("edit", op="delete", dataset=DATASET, meta_digest=digest, episodes=[1])["job_id"]
            told.edit = page.ends(job)
            since = page.now()                    # the idle worker is being shut down just now: nothing may be lost
            page.daten("upload", dataset=DATASET, private=True, expected_hub_sha=head)
            told.upload = page.until("/huggingface/status", lambda s: s["status"] in ("Success", "Failed"), since)
            told.head_after = hub.store.load_refs(DATASET)["main"]
            told.asked = {token for *_, token in hub.asked(DATASET)}

            # A transfer that fails, then one whose student signs out before its worker dies.
            faults = hub.store.ROOT / "faults.json"
            faults.write_text(json.dumps([{"op": "*", "kind": "503", "times": None}]), encoding="utf-8")
            job = page.daten("download", repo_id=DATASET, revision=told.head_after, target=DATASET + "_2",
                             mode="copy")["job_id"]
            told.failed = page.ends(job)
            faults.unlink()
            digest = page.library()["local"][0]["meta_digest"]
            page.ends(page.daten("edit", op="delete", dataset=DATASET, meta_digest=digest, episodes=[1])["job_id"])
            _rested(tier)
            hub.held.set()
            page.daten("upload", dataset=DATASET, private=True, expected_hub_sha=told.head_after)
            assert hub.holding.wait(STEP_S), tier.tail()
            since = page.now()
            told.answers["sign-out while it uploads"] = page.call("/register_hf_user", {"token": ""})
            told.during = page.token_is(True, since)
            (worker,) = _workers(tier)
            worker.kill()
            told.killed = page.until("/huggingface/status", lambda s: s["status"] in ("Success", "Failed"), since)
            told.after_the_kill = page.token_is(False, page.now(), within=SOON_S)
            hub.held.clear()
            told.library_signed_out = page.library()["hub"]["state"]

            # The next student, who leaves in the middle of a download.
            told.answers["another student"] = page.hand_over(MAX)
            told.library_of_the_next = page.library()["hub"]
            public = hub.store.put_tree("max-weber/v1_studio_max", source, private=True,
                                        robot_type="v1_studio")
            hub.holding.clear()
            hub.held.set()
            job = page.daten("download", repo_id="max-weber/v1_studio_max", revision=public,
                             target="max-weber/v1_studio_max", mode="new")["job_id"]
            assert hub.holding.wait(STEP_S), tier.tail()
            left = time.monotonic()
            told.answers["sign-out while it downloads"] = page.call("/register_hf_user", {"token": ""})
            told.cut_off = page.ends(job)
            told.cut_off_s = time.monotonic() - left
            hub.held.clear()
        finally:
            hub.held.clear()
            if page is not None:
                page.close()
            if watcher is not None:
                watcher.end()
                told.watcher = watcher
            tier.stop("shutdown") if tier.process.poll() is None else tier.kill()
        told.lines = tier.stdout + tier.stderr
        again = Tier(app, env=environment, python=product_python)
        try:
            again.wait_ready()
            page = Page(again)
            told.restarted = page.token_is(False, 0)
            told.library_after_the_restart = page.library()["hub"]["state"]
            told.answers["the page hands it over again"] = page.hand_over(LENA)
            told.library_again = page.library()["hub"]["account"]
            page.close()
        finally:
            again.stop("shutdown") if again.process.poll() is None else again.kill()
        told.lines += again.stdout + again.stderr
        # The station writes each of these lines into the tier's log (C4-08a), and one that quotes the token as a server
        # might that sends a request's headers back.
        from edubotics_station import protokoll
        station = protokoll.Protokoll(app / "logs")
        for line in [*told.lines, f"401 for a request with authorization: Bearer {LENA}", f"[FEHLER] {LENA} abgelehnt"]:
            station.add(line, "robot-tier")
        told.shown = station.since(0)
        yield told


@pytest.mark.stack
def test_the_student_fetches_edits_and_uploads_a_private_dataset(story):
    """Acceptance 5 on the whole app: nothing about the dataset was asked as nobody."""
    assert story.before["present"] is False and story.library_before == "no_token"
    assert story.answers["set"]["success"] is True
    assert story.library == ("ok", "lena-schmidt", [DATASET])
    assert story.download["state"] == "done" and story.edit["state"] == "done", (story.download, story.edit)
    assert story.upload["status"] == "Success", (story.upload, story.lines[-40:])
    entries = story.hub.store.commit(DATASET, story.head_after)["tree"]
    assert json.loads(story.hub.store.blob_path(entries["meta/info.json"]["sha256"]).read_bytes())["total_episodes"] == 2
    assert story.asked == {story.LENA}


@pytest.mark.stack
def test_nothing_the_app_wrote_said_or_shows_holds_a_token(story):
    """Acceptance 1, and what the student's classmate could read: every file under the user root, which holds the
    datasets, the Hub's cache with ``hf_xet``'s cache and logs, the temporary folder and the home; every line of every
    process; every command line and environment while they ran."""
    assert story.failed["state"] == "failed" and story.killed["status"] == "Failed"
    assert not (story.app / "hf" / "token").exists(), "a token somebody left behind"
    assert any(path.is_file() for path in story.read_cache.rglob("*")), "nobody read a dataset through it"
    if sys.platform != "win32":
        assert list((story.app / "hf" / "xet" / "logs").glob("*.log")), "hf_xet was not there"
    assert (story.app / "run" / "robot-key" / "hf_token_key.json").is_file()
    log = "".join(path.read_text("utf-8") for path in (story.app / "logs").iterdir())
    assert "401 for a request with authorization: Bearer hf_" in log and len(log.splitlines()) > len(story.lines)
    assert story.shown[-1][1].startswith("[FEHLER] ") and story.LENA not in str(story.shown)
    for token in (story.LENA, story.MAX):
        assert story.holding(token, story.app, story.read_cache) == []
        assert [line for line in story.lines if token in line] == []
    assert story.watcher.leaks == []
    assert story.watcher.seen == {(kind, "1") for kind in KINDS}, "a process nobody looked at"


@pytest.mark.stack
def test_the_search_finds_a_planted_token(story, tmp_path):
    """The three looks above see what they look for."""
    import subprocess
    (tmp_path / "deep" / "er").mkdir(parents=True)
    (tmp_path / "deep" / "er" / "x.log").write_bytes(b"\0" + story.LENA.encode("utf-16-le"))
    (tmp_path / "deep" / "y").write_bytes(b"Bearer " + story.LENA.encode())
    (tmp_path / story.LENA).touch()
    assert len(story.holding(story.LENA, tmp_path)) == 3
    for argv, env in (([story.LENA], {}), ([], {"X": story.LENA})):
        child = subprocess.Popen([sys.executable, "-c", "input()", *argv], stdin=subprocess.PIPE,
                                 env={**story.environment, **env})
        watcher = Watcher(child.pid, (story.LENA,))
        try:
            end = time.monotonic() + STEP_S
            while not watcher.leaks and time.monotonic() < end:
                time.sleep(LOOK_S)
        finally:
            watcher.end()
            child.stdin.close()
            child.wait(STEP_S)
        assert watcher.leaks


@pytest.mark.stack
def test_a_sign_out_in_the_middle_is_remembered_or_ends_the_transfer(story):
    """While the worker uploads, the token stays for it and the robot says so; it is gone once the worker is. A
    download is no reason to wait: it ends at once, and says why."""
    from physical_ai_server.daten import texts_de
    from physical_ai_server.data_processing import record_texts_de
    refused = story.answers["sign-out while it uploads"]
    assert (refused["success"], refused["message"]) == (False, record_texts_de.HF_TOKEN_CLEAR_QUEUED_DE)
    assert story.during["busy"] is True and story.after_the_kill["fp"] is None
    assert story.library_signed_out == "no_token"
    assert story.answers["sign-out while it downloads"]["success"] is True
    assert (story.cut_off["code"], story.cut_off["message"]) == (
        "token_changed", f"{texts_de.DOWNLOAD_TOKEN_CHANGED_DE} {texts_de.UNCHANGED_DE}")
    assert story.cut_off_s < SOON_S
    assert not list((story.app / "datasets" / "max-weber" / "v1_studio_max").rglob("info.json"))


@pytest.mark.stack
def test_the_next_student_sees_nothing_of_the_one_before(story):
    assert story.answers["another student"]["success"] is True
    assert (story.library_of_the_next["account"], story.library_of_the_next["entries"]) == ("max-weber", [])


@pytest.mark.stack
def test_a_new_tier_knows_no_token_until_the_page_brings_it(story):
    """Acceptance 8. The page sees ``present: false`` for an account that has one and hands it over by itself
    (``syncDecision.js``); nothing on the PC could."""
    assert (story.restarted["present"], story.restarted["fp"]) == (False, None)
    assert story.library_after_the_restart == "no_token"
    assert story.answers["the page hands it over again"]["success"] and story.library_again == "lena-schmidt"


SPEAKS = {"the Hub's client": """
from huggingface_hub import HfApi
HfApi(token=TOKEN).whoami()
""", "hf_xet, which renews its own": """
import hf_xet
with hf_xet.XetSession().new_upload_commit(token_refresh_url="https://huggingface.co/api/datasets/a/b/xet-write-token/main",
        token_refresh_headers={"authorization": "Bearer " + TOKEN}, custom_headers={}) as commit:
    commit.start_upload_bytes(b"x" * 1000)
"""}


@pytest.mark.stack
@pytest.mark.parametrize("who", SPEAKS)
def test_a_schools_proxy_is_told_an_address_and_no_token(tmp_path, who):
    """P17: both clients ask the proxy for a tunnel and say who they are only inside it, to a certificate they trust.
    (A school that opens TLS with a certificate of its own reads it there, like every password; the sheet for its IT
    asks it to leave the Hub alone.)"""
    import subprocess
    sys.path.insert(0, str(HERE / "tools"))
    from school_network import SchoolNetwork
    token = "hf_" + "a" * 34
    with SchoolNetwork(tmp_path) as school:
        environment = tier_environment(tmp_path, HTTPS_PROXY=f"http://{school.address}", NO_PROXY=None, no_proxy=None)
        child = subprocess.Popen([sys.executable, "-c", f"TOKEN = {token!r}\n" + SPEAKS[who]], env=environment,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + STEP_S
            while not school.heads and time.monotonic() < end:
                time.sleep(LOOK_S)
        finally:
            child.kill()                                  # hf_xet would try for minutes
            child.wait(STEP_S)
        assert school.heads and all(head.startswith("CONNECT huggingface.co:443 ") for head in school.heads)
        assert not [head for head in school.heads if token in head or "authorization" in head.lower()]
        assert school.requests == []                      # nobody spoke to a stranger's certificate


@pytest.mark.depsfree
def test_no_module_of_the_tier_sets_what_the_station_hands_down():
    """Acceptance 4: the library reads its three variables once, at its import, so a module that set one would come
    too late for whoever imported it first."""
    import ast
    names = {"HF_HUB_DISABLE_IMPLICIT_TOKEN", "HF_HUB_DISABLE_TELEMETRY", "HF_HOME"}

    def sets(source):
        tree = ast.parse(source)
        targets = [t for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign))
                   for t in (node.targets if isinstance(node, ast.Assign) else [node.target])]
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and node.func.attr in ("putenv", "setdefault", "update", "__setitem__", "setattr")]
        return [node.lineno for node in [t for t in targets if isinstance(t, (ast.Subscript, ast.Attribute))] + calls
                if any(isinstance(n, ast.Constant) and n.value in names or getattr(n, "attr", None) in names
                       or isinstance(n, ast.keyword) and n.arg in names for n in ast.walk(node))]
    files = sorted((REPO / "native" / "engine" / "edubotics_robot").rglob("*.py"))
    assert files and {p.name: sets(p.read_text(encoding="utf-8")) for p in files
                      if sets(p.read_text(encoding="utf-8"))} == {}
    for planted in ('import os\nos.environ["HF_HOME"] = "x"', 'import os\nos.environ.update(HF_HOME="x")',
                    'import os\nos.putenv("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")',
                    'from huggingface_hub import constants as c\ndef f():\n    c.HF_HUB_DISABLE_IMPLICIT_TOKEN = True'):
        assert sets(planted), planted
