---
id: D-20261215-engine-network-trust-in-c4-07
date: 2026-12-15
status: accepted
decided-by: conductor
title: The engine trusts the Windows certificate store and the school's proxy (C4-07's scope, built as P17)
amended-by: D-20261222-no-session-reads-the-netrc
---

# The engine trusts the Windows certificate store and the school's proxy (C4-07's scope, built as P17)

## Context
The native engine verifies TLS against certifi's bundle and has no proxy plumbing (no `truststore`, `HTTPS_PROXY`,
WinHTTP or `trust_env` anywhere under `native/`); a school network that inspects TLS or needs its proxy would break
every cloud call of the engine, while the browser half (WebView2) already honours the system settings (E2E-09).

## Options
- Leave it until a school reports it.
- `truststore` plus the system proxy resolved through WinHTTP, in the station's process start (C4-07's scope).

## Decision
The architect's design (the review spec's P16 item 1), which the owner released together with the
whole spec ("give an extreme precise agent the task to do all fixes from the spec",
`D-20261215-review-fixes-released`) without deciding it item by item: in C4-07's scope and built right after it as P17: `truststore.inject_into_ssl()` first in every engine process that
makes HTTPS calls; the system proxy, PAC included, resolved through WinHTTP once per fixed cloud origin and handed to
the children as `HTTPS_PROXY`/`NO_PROXY`; every aiohttp session `trust_env=True`. The school-PC record gains the network
row (session B). P17 itself waits for C4-07.

## Consequences
Spec C's index row and appendix 5 name it under C4-07; appendix 3 gains the row; `SCHOOL-PC`'s record names the
network check. The WSL product stays as it is.

## Source
`docs/plans/2026-12-15-e2e-review-fixes/SPEC.md` P16 item 1 and P17 (untracked); VERIFY E2E-09.
