---
id: D-20261222-no-session-reads-the-netrc
date: 2026-12-22
status: accepted
decided-by: conductor
title: The engine's sessions are handed their proxy; none uses aiohttp's trust_env
amends: D-20261215-engine-network-trust-in-c4-07
---

# The engine's sessions are handed their proxy; none uses aiohttp's trust_env

## Context
The amended decision says "every aiohttp session `trust_env=True`". aiohttp reads more than the proxy variables with
it: the account's netrc. The check of P17 showed on the real cloud client that a `default` entry there ends every
cloud call (aiohttp refuses its own `Authorization` header beside the netrc's), and that its password goes to the
school's proxy as `Proxy-Authorization`.

## Options
- Keep `trust_env=True` and tell people to clear their netrc.
- Resolve the proxy from the two variables once per client and hand it over as `proxy=`.

## Decision
The second one, in the conductor's brief for P17's fix round: no credentials may be read or sent, and no session of
ours uses `trust_env`. `cloud_client.py::proxy_for` reads the proxy as urllib does; a session on loopback gets none.

## Consequences
`native/tests/test_network_trust.py` holds every session to it. In the images, where no proxy variable is set, the
client behaves as before P17. Everything else of the amended decision stays.
