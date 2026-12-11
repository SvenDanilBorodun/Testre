# Spike results

One record per spike and context, copied here from a run (never written here by a script):

- `github/<spike>.json` — from the artifact `spike-records-<group>` of a `spike/*` branch's run;
- `schoolpc/<spike>.json` — from the zip `windows/schoolpc/run_all.ps1` packs on a school PC.

Each must validate (`python3 native/spikes/windows/spike_common.py validate <file>`), and every
failed check must have its row in `../DECISIONS.md` (`spike_common.py audit`; `--complete` also
requires every record `windows/groups.json` names). Example records (not results) live in
`windows/schema/examples/`.

Empty until the first runs (B04's and B05's external gates).
