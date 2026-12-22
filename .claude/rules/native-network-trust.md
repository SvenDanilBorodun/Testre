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
---

# native-network-trust

_Spec C, P17 (in C4-07's scope): whom the engine's own HTTPS calls trust and which way they leave a school's network. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Whom a call trusts

- **`net_trust.py::trust_the_system_store()` is the first thing every engine process does that makes HTTPS calls**: the station, the robot tier, the Daten sidecar. It injects `truststore` into `ssl`, so Windows itself judges a chain, host name included, without asking for a revocation list. aiohttp makes its TLS contexts when it is imported and keeps them: the call goes in front of that import, which is why `main()` of the station and of the robot tier import their servers themselves. `test_network_trust.py::PROCESSES` lists the processes; a new one that calls out joins it.
- **A process the server package starts itself** calls `utils/system_trust.py`: the same hook where the engine is, nothing in an image or a test without one.
- **certifi's list stays good beside the store** (httpx loads it for the Hub, `cloud_client.py` for the cloud): Windows may lack an authority until Windows Update has brought it, which a school may block. Never replace the store by it: a school's inspection certificate is in the store alone, and Python 3.13 refuses many of those by itself (`VERIFY_X509_STRICT`).

## Which way it leaves

- **`school_proxy.py` asks Windows, in Microsoft's order**: detection and the script, then the fixed proxy with its exceptions, then directly. Once per address of `HOSTS`, which are the engine's own (the cloud API, the Hub, its storage, `cloud_protocol.CLOUD_BASE_URL`); the page's calls go through WebView2, which follows Windows by itself.
- **The answer is the station's own `HTTPS_PROXY` and `NO_PROXY`**, which each child inherits when it is started. The first address that needs a proxy names the one variable; a host whose answer was DIRECT and every loopback name are in `NO_PROXY`; two different proxies are one English log line. A variable somebody set is left alone, and Windows is not asked.
- **Never on anybody's time**: `SchoolProxy.look_up()` answers with a daemon thread; the page is served meanwhile. Detection takes seconds, a script up to a minute.
- **A running child keeps what it was started with.** Every look-up starts from what was there before the first one, so whoever starts the robot tier asks again first (C4-08a) and a laptop at home loses the school's proxy with that start.
- **The proxy is asked with one `CONNECT` per address, and what it refuses is said in German** with what the IT has to do: a sign-in (407), a refusal, silence. Nothing asks for, stores, sends or logs credentials; a password in a setting is cut off.
- **A session that leaves the PC has `trust_env=True`; one that stays has none** (`test_network_trust.py::LOOPBACK_ONLY` is the whole list): the station's hops carry the internal secret, and no proxy may hear it.
- The WinHTTP half runs against stand-ins through ctypes' real marshalling everywhere and against the real one on the Windows leg. What a school's own network does is rig gate CI-2 (`docs/KNOWN-ISSUES.md`).
