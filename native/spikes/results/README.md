# Spike results

One record per spike and context, copied here from a run (never written here by a script):

- `github/<spike>.json` — from the artifact `spike-records-<group>` of a `spike/*` branch's run;
- `schoolpc/<spike>.json` — from the zip `windows/schoolpc/run_all.ps1` packs on a school PC.

Each must validate (`python3 native/spikes/windows/spike_common.py validate <file>`), and every
failed check must have its row in `../DECISIONS.md` (`spike_common.py audit`; `--complete` also
requires every record `windows/groups.json` names). Example records (not results) live in
`windows/schema/examples/`.

`github/` holds run 2's records of B04's eight spikes (2026-12-11; `../DECISIONS.md` has the status).
`schoolpc/` stays empty until the school-PC kit runs, and the sandbox spikes S1–S5 and S-J (B05) have
no record until their `spike/sandbox-*` run: the rest of B04's and B05's external gates.
