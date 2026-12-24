# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every HTTPS call of the engine trusts the operating system's store and takes the school's proxy (spec C, C4-07's
scope, P17; E2E-09).

The calls are the engine's real ones - the Hub's client, the Daten sidecar's, the cloud client's - in a child process,
through a proxy that opens TLS as a school's filter does (``tools/school_network.py``). The ``windows`` tests ask the
real WinHTTP with a real script, and Windows' own judgement of a certificate nobody trusts.
"""

from __future__ import annotations

import ast
import contextlib
from pathlib import Path
import sys
import threading

import pytest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HERE / "tools"))
sys.path.insert(0, str(REPO / "native" / "protocol"))
import product_path  # noqa: E402
import reference_paths  # noqa: E402
from school_network import SchoolNetwork, engine_child  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401 - a fixture

SERVER = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))

TRUST = "from edubotics_proc import net_trust\nnet_trust.trust_the_system_store()\n"
CALLS = {
    "the Hub's client": ("huggingface.co", """
from huggingface_hub import HfApi
try:
    say(ok=HfApi().dataset_info("lena/omx").id == "lena/omx")
except Exception as error:
    say(ok=False, error=repr(error))
"""),
    "the sidecar's client": ("huggingface.co", """
from physical_ai_server.daten import hub_reads
hub_reads.install_client_factory()
from huggingface_hub import HfApi
try:
    say(ok=HfApi().dataset_info("lena/omx").id == "lena/omx")
except Exception as error:
    say(ok=False, error=repr(error))
"""),
    "the cloud client": ("modal.direct", """
import time
from physical_ai_server.inference import cloud_client
HELLO = {"robot_type": "v1_studio", "robot_profile": "v1_studio", "cameras": [("gripper", 640, 480)], "state_dim": 6, "fps": 30.0}
client = cloud_client.CloudClient(token="t" * 40, edge_token="e" * 40, conn_id="c" * 16, hello=HELLO)
client.start()
end = time.monotonic() + 60
while client.snapshot().phase == "connecting" and time.monotonic() < end:
    time.sleep(0.02)
say(ok=client.snapshot().end.code == "cloud_unavailable", error=client.snapshot().end.code)     # answered, by no server
client.close("user")
""")}


EACH_CALL = pytest.mark.parametrize("call", CALLS)


def _child(code: str, **how) -> dict:
    return engine_child(sys.executable, [*product_path.ROOTS, SERVER], code, **how)


@pytest.fixture
def school(tmp_path):
    with SchoolNetwork(tmp_path) as network:
        yield network


@pytest.mark.stack
@EACH_CALL
def test_a_call_takes_the_proxy_and_the_schools_certificate(school, call):
    """Acceptance 1 and 2 on the wire: CONNECT to the school's proxy, then a chain only the operating system's store
    knows, and the call succeeds. The store was asked about exactly that host."""
    host, code = CALLS[call]
    said = _child(TRUST + code + "say(judged=sorted(set(judged)))\n", env={"HTTPS_PROXY": f"http://{school.address}"})
    assert said["ok"], said
    assert {target.split(":")[1] for target in school.connected} == {"443"}
    assert all(target.split(":")[0].endswith(host) for target in school.connected) and school.requests
    assert [name for name in said["judged"] if name.endswith(host)] == said["judged"] != []
    assert set(school.protocols) == {"http/1.1"}                 # what each of them offered, before a server chooses


@pytest.mark.stack
@EACH_CALL
def test_without_the_hook_the_same_call_fails(school, call):
    """What a school with such a filter had before: the certificate is refused and no request leaves."""
    said = _child(CALLS[call][1], env={"HTTPS_PROXY": f"http://{school.address}"})
    assert not said["ok"] and school.connected and school.requests == [], said


@pytest.mark.stack
@EACH_CALL
def test_a_certificate_no_store_knows_is_still_refused(tmp_path, call):
    """The hook moves the judgement to the store; it never drops it."""
    import school_network

    with SchoolNetwork(tmp_path) as network:
        _, stranger = school_network._authority_and_certificate(tmp_path, authority="Irgendwer")
        network._tls.load_cert_chain(stranger)
        said = _child(TRUST + CALLS[call][1], env={"HTTPS_PROXY": f"http://{network.address}"})
    assert not said["ok"] and network.requests == [], said


@pytest.mark.stack
def test_the_cloud_client_also_takes_what_certifi_knows(school):
    """As pip does it, and as httpx does for the Hub: Windows fetches a missing authority from Windows Update, which a
    school may block. An authority only certifi's list holds is good enough for the cloud client too."""
    code = f"import certifi\ncertifi.where = lambda: {str(school.authority)!r}\n" + CALLS["the cloud client"][1]
    said = _child(code, env={"HTTPS_PROXY": f"http://{school.address}"}, store=False)
    assert said["ok"] and school.requests, said


@pytest.mark.stack
def test_the_cloud_client_reads_no_password_of_the_account(school, tmp_path):
    """A ``default`` entry in the account's netrc is for every machine there is: aiohttp's ``trust_env`` hands it to the
    proxy, and refuses its own request over it. The client reads the two variables and nothing else."""
    netrc = tmp_path / "netrc"
    netrc.write_text("default login lena password " + "p" * 9 + "\n", encoding="utf-8")
    said = _child(TRUST + CALLS["the cloud client"][1],
                  env={"HTTPS_PROXY": f"http://{school.address}", "NETRC": str(netrc)})
    assert said["ok"] and school.requests, said
    assert school.heads and "authorization" not in "".join(school.heads).lower()


# What each library makes of the environment: the client of ours (aiohttp), httpx (the Hub), urllib (LeRobot, urllib3).
WAYS = """
import urllib.request
import httpx
from physical_ai_server.inference.cloud_client import proxy_for
def by_ours(host):
    return (proxy_for(f"https://{host}/x") or "//").split("/")[2] or None
def by_httpx(host):
    transport = httpx.Client()._transport_for_url(httpx.URL(f"https://{host}/x"))
    url = getattr(getattr(transport, "_pool", None), "_proxy_url", None)
    return f"{url.host.decode()}:{url.port}" if url else None
def by_urllib(host):
    return None if urllib.request.proxy_bypass(host) else urllib.request.getproxies().get("https", "//").split("/")[2] or None
def ways(*hosts):
    say(**{by.__name__: [by(host) for host in hosts] for by in (by_ours, by_httpx, by_urllib)})
"""


@pytest.mark.stack
@pytest.mark.parametrize("no_proxy, direct", [("", []), (",hf.co", ["us.aws.cdn.hf.co", "eu.aws.cdn.hf.co"]),
                                              (",huggingface.co", ["huggingface.co"])])
def test_the_libraries_read_the_two_variables_as_they_are_meant(no_proxy, direct):
    """A name whose answer was DIRECT with everything under it, loopback, and everything else: urllib, httpx and the
    cloud client agree on ``HTTPS_PROXY`` and ``NO_PROXY``."""
    hosts = ["huggingface.co", "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co", "localhost", "127.0.0.1"]
    said = _child(WAYS + f"ways(*{hosts!r})\n", store=False, env={
        "HTTPS_PROXY": "http://proxy.example:8080", "NO_PROXY": "localhost,127.0.0.1,::1" + no_proxy})
    wanted = [None if host in [*direct, "localhost", "127.0.0.1"] else "proxy.example:8080" for host in hosts]
    assert said == {"by_ours": wanted, "by_httpx": wanted, "by_urllib": wanted}


# CPython's own Windows branch of ``urllib.request``, which each library asks, over a stand-in for the registry's one key
# of the proxy settings; on Windows every other key is the real one's.
REGISTRY = """
import importlib.util, os, sys, types, urllib.request
try:
    import winreg as real
except ImportError:
    real = types.ModuleType("winreg")
settings = types.SimpleNamespace(Close=lambda: None)
winreg = types.ModuleType("winreg")
vars(winreg).update(vars(real), HKEY_CURRENT_USER=1)
winreg.OpenKey = lambda root, path, *more: settings if path.endswith("Internet Settings") else real.OpenKey(root, path, *more)
winreg.QueryValueEx = lambda key, name: (values[name], 1) if key is settings else real.QueryValueEx(key, name)
sys.modules["winreg"] = winreg
spec = importlib.util.find_spec("urllib.request")
request = importlib.util.module_from_spec(spec)
here = os.name, sys.platform
os.name, sys.platform = "nt", "win32"
try:
    spec.loader.exec_module(request)
finally:
    os.name, sys.platform = here
sys.modules["urllib.request"] = urllib.request = request
"""


@pytest.mark.stack
@pytest.mark.parametrize("fixed, bypass, script, wanted", [
    ("fixed.example:8080", "<local>", "", [None, None, None]),
    ("socks=s.example:1080", "", None, [None, None, None]),
    ("fixed.example:8080", "*.co;*.direct;*.railway.app", None, [None, None, None]),
    ("fixed.example:8080", "huggingface.co", None, [None, "fixed.example:8080", "fixed.example:8080"]),
    ("fixed.example:8080", "", "p.example:3128", ["p.example:3128"] * 3), ("", "", None, [None, None, None])],
    ids=["the script says DIRECT", "SOCKS alone", "all bypassed", "one bypassed", "the script names another", "nothing"])
def test_the_registrys_proxy_never_wins_over_windows_answer(fixed, bypass, script, wanted):
    """CPython falls back to the fixed proxy of the registry where neither variable is set, and knows neither the script
    nor, in httpx, the exceptions; a SOCKS one ends ``httpx.Client()``. After the look-up every library goes the way
    Windows answered."""
    said = _child(f"fixed, bypass, script = {fixed!r}, {bypass!r}, {script!r}\n"
                  "values = dict(ProxyEnable=int(bool(fixed)), ProxyServer=fixed, ProxyOverride=bypass)\n" + REGISTRY + """
from edubotics_station import school_proxy
class Windows:
    settings = school_proxy.Settings(False, "" if script is None else "http://wpad/p.pac", fixed, bypass)
    def ask(self, url, settings):
        return script, ""
    def close(self):
        pass
school_proxy._windows = Windows
school_proxy._answer_to_connect = lambda proxy, host: (200, "")
assert school_proxy.SCHOOL_PROXY.look_up().wait(10)
""" + WAYS + "ways(school_proxy.HUB, 'us.aws.cdn.hf.co', school_proxy.CLOUD)\n", store=False)
    assert said == {"by_ours": wanted, "by_httpx": wanted, "by_urllib": wanted}


# ── every process that makes such a call ─────────────────────────────────────────────────────────────────────

PROCESSES = {
    "the station": """
import io, types
from edubotics_station import __main__ as station
station.asyncio.run = lambda coroutine, **how: (coroutine.close(), report())[1]
station.Channel.from_handle = lambda number: None
sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(b"k" * 43 + b"\\n"))
station.main(["--control", "0", "--web", web])
""",
    "the robot tier": """
import io, types
from edubotics_robot import __main__ as tier
tier.Control.from_handle = lambda number: types.SimpleNamespace(end_tier=None, ready_fields={})
tier.bootstrap.boot = lambda *args, **how: report()
tier.bootstrap.missing_environment = lambda environ: []
sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(b"k" * 43 + b"\\n"))
tier.main(["--control", "0"])
""",
    "the Daten sidecar": """
from edubotics_robot import sidecar
from edubotics_robot import bootstrap
bootstrap.install(with_shim=False)
from physical_ai_server.daten import http_server
http_server.main = lambda argv: report()
sidecar.child_main([])
"""}


@pytest.mark.stack
@pytest.mark.parametrize("process", PROCESSES)
def test_every_process_asks_the_store_from_its_first_line_on(tmp_path, process):
    """Acceptance 1: ``ssl.create_default_context()`` is truststore's in every engine process that makes HTTPS calls,
    and so is the context aiohttp makes when it is imported, which no later hook reaches."""
    from test_front_local_zone import write_web

    code = f"web = {str(write_web(tmp_path))!r}\n" + """
import os, ssl, sys, truststore
os.environ["LOCALAPPDATA"] = web
def report():
    import aiohttp.connector as connector
    say(default=type(ssl.create_default_context()) is truststore.SSLContext,
        aiohttps=type(connector._SSL_CONTEXT_VERIFIED) is truststore.SSLContext)
    return 0
""" + PROCESSES[process]
    assert _child(code, store=False) == {"default": True, "aiohttps": True}


@pytest.mark.stack
def test_the_station_asks_windows_without_waiting_for_it(tmp_path):
    """The look-up runs beside the start: the page is served while detection still searches."""
    from test_front_local_zone import write_web

    said = _child(f"web = {str(write_web(tmp_path))!r}\n" + """
import io, os, threading, time, types
os.environ["LOCALAPPDATA"] = web
from edubotics_station import __main__ as station, school_proxy
class Slow:
    settings = school_proxy.Settings(True, "", "", "")
    def ask(self, url, settings):
        asked.set()
        time.sleep(60)
    def close(self):
        pass
asked = threading.Event()
school_proxy._windows = Slow
station.asyncio.run = lambda coroutine, **how: (coroutine.close(), say(asked=asked.wait(10), after=time.monotonic() - started))[1]
station.Channel.from_handle = lambda number: None
import sys
sys.stdin = types.SimpleNamespace(buffer=io.BytesIO(b"k" * 43 + b"\\n"))
started = time.monotonic()
station.main(["--control", "0", "--web", web])
say(ended=time.monotonic() - started)
os._exit(0)
""", store=False)
    assert said["asked"] and said["after"] < 5.0 and said["ended"] < 5.0, said


@pytest.mark.depsfree
def test_a_worker_of_the_server_package_asks_it_where_there_is_an_engine(monkeypatch):
    """``utils/system_trust.py``, the one line of the Hub's worker and the download worker: the engine's hook where the
    engine is, nothing in an image or a test that has none."""
    import importlib.util
    import types

    spec = importlib.util.spec_from_file_location("system_trust_alone",
                                                  SERVER / "physical_ai_server" / "utils" / "system_trust.py")
    system_trust = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(system_trust)
    called = []
    hook = types.SimpleNamespace(trust_the_system_store=lambda: called.append(True))
    monkeypatch.setitem(sys.modules, "edubotics_proc", types.SimpleNamespace(net_trust=hook))
    system_trust.trust_the_system_store()
    assert called == [True]
    monkeypatch.setitem(sys.modules, "edubotics_proc", None)              # what an import of a missing package meets
    system_trust.trust_the_system_store()
    assert called == [True]


# Sessions that never leave the PC. They carry the internal secret, which opens the arm: no proxy may ever hear it.
LOOPBACK_ONLY = {"native/engine/edubotics_station/proxy.py": "the station's hops to the robot tier and the sidecar"}


@pytest.mark.depsfree
def test_every_session_that_leaves_the_pc_takes_the_way_out():
    """Acceptance 4: aiohttp takes a proxy only when it is told: ``proxy=proxy_for(<address>)`` for every session but
    those of ``LOOPBACK_ONLY``, which may not even name one. ``trust_env`` is nobody's: it reads the account's netrc
    too; httpx reads the two variables unless it is told not to."""
    seen, wrong = set(), []
    for root in (ENGINE, SERVER / "physical_ai_server"):
        for path in sorted(root.rglob("*.py")):
            name = path.relative_to(REPO).as_posix()
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                given = {word.arg: ast.unparse(word.value) for word in node.keywords}
                bad = "trust_env" in given or (name in LOOPBACK_ONLY and "proxy" in given)
                if ast.unparse(node.func).split(".")[-1] == "ClientSession":
                    seen.add(name)
                    bad = bad or (name not in LOOPBACK_ONLY and not given.get("proxy", "").startswith("proxy_for("))
                if bad:
                    wrong.append(f"{name}:{node.lineno}")
    assert wrong == []
    assert seen == {*LOOPBACK_ONLY, reference_paths.CLOUD_CLIENT}


# ── the real Windows ─────────────────────────────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def _script_server(script: str):
    """An HTTP server that hands out the school's script; WinHTTP takes http and https addresses only."""
    import http.server

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = script.encode("ascii")
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ns-proxy-autoconfig")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/proxy.pac"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(10)


@pytest.mark.windows
def test_the_real_winhttp_answers_on_a_pc_without_a_proxy(record_property):
    """Acceptance 5: the settings are read and every address gets its answer, without an error."""
    import time

    from edubotics_station import school_proxy

    started = time.monotonic()
    windows = school_proxy._windows()
    answers = school_proxy.windows_answers(school_proxy.HOSTS, windows)
    record_property("settings", str([bool(part) for part in windows.settings]))
    record_property("answered_s", round(time.monotonic() - started, 3))
    assert set(answers) == set(school_proxy.HOSTS)


@pytest.mark.windows
def test_the_real_winhttp_runs_a_real_script(record_property):
    """WinHTTP fetches the script and runs it for each address: two proxies, DIRECT, and an address that has none."""
    from edubotics_station import school_proxy

    script = """function FindProxyForURL(url, host) {
        if (host == "huggingface.co") return "PROXY a.schule.example:8080; PROXY b.schule.example:3128; DIRECT";
        if (dnsDomainIs(host, ".modal.direct")) return "PROXY c.schule.example:3128";
        return "DIRECT"; }"""
    windows = school_proxy._windows()
    with _script_server(script) as address:
        windows.settings = school_proxy.Settings(False, address, "fixed.example:1", "")
        raw = windows.ask("https://huggingface.co/", windows.settings)
        record_property("list", str(raw))
        assert school_proxy.windows_answers(school_proxy.HOSTS, windows) == {
            school_proxy.API: [], school_proxy.HUB: ["a.schule.example:8080", "b.schule.example:3128"],
            "cas-server.xethub.hf.co": [], "us.aws.cdn.hf.co": [], school_proxy.CLOUD: ["c.schule.example:3128"]}


@pytest.mark.windows
def test_a_script_nobody_serves_falls_back_to_the_fixed_proxy(record_property):
    from edubotics_station import school_proxy

    windows = school_proxy._windows()
    windows.settings = school_proxy.Settings(False, "http://127.0.0.1:1/proxy.pac", "fixed.example:8080", "huggingface.co")
    assert school_proxy.windows_answers((school_proxy.API, school_proxy.HUB), windows) == {
        school_proxy.API: ["fixed.example:8080"], school_proxy.HUB: []}


@pytest.mark.windows
@EACH_CALL
def test_windows_itself_judges_the_certificate(school, call, record_property):
    """No stand-in for the store: an authority nobody installed on this PC is refused by Windows, by its own error."""
    code = TRUST + """
import truststore._api as _api
real, codes = _api._verify_peercerts_impl, []
def judge(context, chain, server_hostname=None):
    try:
        real(context, chain, server_hostname=server_hostname)
    except Exception as error:
        codes.append(error.verify_code)
        raise
_api._verify_peercerts_impl = judge
""" + CALLS[call][1] + "say(codes=codes)\n"
    said = _child(code, env={"HTTPS_PROXY": f"http://{school.address}"}, store=False)
    record_property("codes", str(said["codes"]))
    assert not said["ok"] and school.requests == []
    assert set(said["codes"]) == {0x800B0109}                 # CERT_E_UNTRUSTEDROOT


# ── the processes the server package starts itself ───────────────────────────────────────────────────────────

WORKERS = {
    "the Hub's worker": """
from edubotics_robot import bootstrap
bootstrap.install()
from physical_ai_server.data_processing import hf_api_worker
hf_api_worker.DataManager.set_progress_queue = lambda queue: (report(), sys.exit(0))
hf_api_worker.HfApiWorker._worker_process_loop(None, None, None)
""",
    "the download worker": """
import io
from physical_ai_server.daten import download_worker
sys.stdin = io.StringIO("{}\\n")
download_worker.run = lambda request: report() or {}
download_worker.main()
"""}


@pytest.mark.stack
@pytest.mark.parametrize("worker", WORKERS)
def test_a_worker_asks_the_store_for_the_hub(worker):
    """The server package's own processes: the context httpx makes for the Hub's client is truststore's there too."""
    assert _child("""
import sys
def report():
    import httpx, truststore
    say(hub=type(httpx.create_ssl_context()) is truststore.SSLContext)
""" + WORKERS[worker], store=False) == {"hub": True}


@pytest.mark.stack
def test_a_worker_of_its_own_command_line_finds_the_hook(tmp_path, monkeypatch, product_python):  # noqa: F811
    """The download worker starts isolated and is handed the server package's folder alone. ``system_trust.py`` is
    silent where it finds no engine, so one it cannot find would cost a school every download without a word. The
    engine reaches such a child only by the interpreter's own path files, so it is the product's interpreter."""
    import subprocess
    import types

    monkeypatch.syspath_prepend(str(SERVER))
    from physical_ai_server.utils import platform_compat

    (tmp_path / "probe.py").write_text(
        "import ssl, truststore\nfrom edubotics_proc import net_trust\nnet_trust.trust_the_system_store()\n"
        "print(ssl.SSLContext is truststore.SSLContext)\n", encoding="utf-8")
    monkeypatch.setattr(platform_compat.sys, "flags", types.SimpleNamespace(isolated=1))
    argv = platform_compat.worker_argv("probe", 10, python=str(product_python))
    assert "-I" in argv and argv[-2] == str(SERVER)
    done = subprocess.run([*argv[:-2], str(tmp_path), "probe"], capture_output=True, text=True, encoding="utf-8",
                          timeout=60, stdin=subprocess.DEVNULL)
    assert done.stdout.strip() == "True", done.stderr
