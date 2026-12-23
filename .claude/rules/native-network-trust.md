---
paths:
  - "native/engine/edubotics_proc/net_trust.py"
  - "native/engine/edubotics_station/school_proxy.py"
  - "native/tests/test_network_trust.py"
  - "native/tests/test_school_proxy.py"
  - "native/tests/tools/school_network.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/utils/system_trust.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_station/__main__.py"
  - "native/engine/edubotics_station/proxy.py"
  - "native/engine/edubotics_robot/__main__.py"
  - "native/engine/edubotics_robot/sidecar.py"
  - "native/packaging/requirements-engine.in"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_client.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/inference/cloud_protocol.py"
  - "docs/ORANGE_PI_IT_NETZWERK.md"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/data_processing/hf_api_worker.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/daten/download_worker.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/utils/platform_compat.py"
---

# native-network-trust

_Spec C, P17 (in C4-07's scope): whom the engine's own HTTPS calls trust and which way they leave a school's network. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Whom a call trusts

- **`net_trust.py::trust_the_system_store()` is the first thing every engine process does that makes HTTPS calls**: the station, the robot tier, the Daten sidecar. It injects `truststore` into `ssl`, so Windows itself judges a chain, host name included, without asking for a revocation list. aiohttp makes its TLS contexts when it is imported and keeps them: the call goes in front of that import, which is why `main()` of the station and of the robot tier import their servers themselves. `test_network_trust.py::PROCESSES` lists the processes; a new one that calls out joins it.
- **A process the server package starts itself** calls `utils/system_trust.py`: the same hook where the engine is, nothing in an image or a test without one. There are two that call out, each with it as its first statement: the Hub's worker (`HfApiWorker._worker_process_loop`) and the download worker (`download_worker.py::main`), listed in `test_network_trust.py::WORKERS`; the edit worker makes no HTTPS call. It says nothing where it finds no engine, so a test starts the isolated command line of `platform_compat.worker_argv` and looks. The Hub's worker has imported aiohttp by then (LeRobot does, at the module's import), whose own contexts stay certifi's: nothing in it may call out through aiohttp, and the Hub's client is httpx, which makes its context afterwards.
- **certifi's list stays good beside the store** (httpx loads it for the Hub, `cloud_client.py` for the cloud): Windows may lack an authority until Windows Update has brought it, which a school may block. Never replace the store by it: a school's inspection certificate is in the store alone, and Python 3.13 refuses many of those by itself (`VERIFY_X509_STRICT`).

## Which way it leaves

- **`school_proxy.py` asks Windows, in Microsoft's order**: detection and the script, then the fixed proxy, then directly; a list of exceptions holds for the answer it came with. Once per address of `ADDRESSES`, the ONE list of what a school's IT frees: the Hub, its storage (`*.hf.co`, asked by the two hosts its client uses today: the CDN's name changes with the region), `cloud_protocol.CLOUD_BASE_URL`, and the cloud API, which the page calls and no process of the engine yet. A test holds it to the network sheet, `docs/ORANGE_PI_IT_NETZWERK.md`. The page's calls go through WebView2, which follows Windows by itself.
- **The answer is the station's own `HTTPS_PROXY` and `NO_PROXY`**, which each child inherits when it is started. The first address that needs a proxy names the one variable; every name whose answer was DIRECT and every loopback name are in `NO_PROXY`; two different proxies are one English log line. A variable somebody set is left alone, and Windows is not asked.
- **„All directly" beside a fixed proxy is `NO_PROXY=*`, never no variable**: without one urllib, httpx and `hf_xet` take the fixed proxy from the registry themselves, whatever the script said, httpx without its exceptions and with a `ValueError` over a SOCKS one.
- **Never on anybody's time**: `SCHOOL_PROXY.look_up()` answers with an event that is set as soon as the variables are; the page is served meanwhile. Detection takes seconds, a script up to a minute.
- **A running child keeps what it was started with.** Every look-up starts from what was there before the first one, so the supervisor asks `SCHOOL_PROXY` again before every start of the robot tier, waits for the event and copies the environment after it with `SCHOOL_PROXY.environment()` (a copy made while the variables change can fail), and a laptop at home loses the school's proxy with that start.
- **The proxy is then asked with one `CONNECT` per address, all at once.** One that answers for none of them gives way to the next one Windows names that answers, and the next look-up begins with that one; an address without an answer says nothing about the others. An error for one of the Hub's storage hosts, while another one passes, is an English line only: the Hub gives hosts up. What is not let through is said in German, with the names the IT frees and what is to be done, each its own errand: a sign-in (407), a web page (3xx, 511), a refusal, an error of the proxy or no answer for an address (5xx), silence. A check that a later look-up has overtaken changes nothing and has no German line. Nothing asks for, stores, sends or logs credentials; a password in a setting is cut off.
- **No session of ours uses aiohttp's `trust_env`**: it reads the account's netrc too, sends its password to the proxy, and a `default` entry ends every cloud call. A session that leaves the PC is handed its proxy once, `proxy=proxy_for(<address>)` (`cloud_client.py::proxy_for`); one that stays has none (`test_network_trust.py::LOOPBACK_ONLY` is the whole list): the station's hops carry the internal secret, and no proxy may hear it.
- The WinHTTP half runs against stand-ins through ctypes' real marshalling everywhere and against the real one on the Windows leg. What a school's own network does is rig gate CI-2 (`docs/KNOWN-ISSUES.md`).
