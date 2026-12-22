# Spike results

One record per spike and context, copied here from a run (never written here by a script):

- `github/<spike>.json` — from the artifact `spike-records-<group>` of a `spike/*` branch's run;
- `github/<spike>-<date>.json` — the same from a later run, when the first run's record stays: the date is the
  one in its `record_id`;
- `schoolpc/<spike>.json` — from the zip `windows/schoolpc/run_all.ps1` packs on a school PC.

Each must validate (`python3 native/spikes/windows/spike_common.py validate <file>`), and every
failed check must have its row in `../DECISIONS.md` (`spike_common.py audit`; `--complete` also
requires every record `windows/groups.json` names). Example records (not results) live in
`windows/schema/examples/`.

`github/` holds run 2's records of B04's eight spikes (2026-12-11), sandbox run 6's records of B05's six
spikes S1–S5 and S-J (2026-12-12; `../DECISIONS.md` has the status), and the stack group's five records of the
run that decided gate B-S7-061 (2026-12-22, run 51017202045: `S7-20261222.json` holds the 0.6.1 checks). `schoolpc/` stays empty until the
school-PC kit runs: the rest of B04's and B05's external gates.
