# School-PC spike kit (spec B, B04; appendix proofs §3.2)

The owner runs this on a real school PC, **logged in as a standard school user** (no administrator
account, no "Run as administrator" at any step). The GitHub runner is Windows Server with
Defender's real-time scanning off; this run is the authority.

## Build the kit (on the development machine)

```bash
native/spikes/windows/schoolpc/make_kit.sh edubotics-spikes-kit.zip
```

It zips one commit (it refuses uncommitted changes under `native/spikes`) and prints the commit and
the zip's sha256. Copy the zip to the school PC (USB stick or a download).

## On the school PC

Before you start:
- Log in as a **standard** user. The kit refuses an administrator account or an elevated window.
- Plug in **HAT (A) by both USB ports** and the **plain adapter** (Waveshare Bus Servo Adapter (A)),
  with the **12 V supply OFF** (S13a opens their COM ports once; with the power off nothing can move).
- Plug in a USB camera (S16 opens it once with today's capture settings).
- Leave the PC on mains for the first run.

1. Unpack the zip, for example to `Downloads\edubotics-spikes\` (right-click → "Extract all").
2. Open **Windows PowerShell** (Start → type "PowerShell" → open it normally, NOT as administrator).
3. Run (with the network ON):
   ```
   cd $HOME\Downloads\edubotics-spikes
   powershell -ExecutionPolicy Bypass -File native\spikes\windows\schoolpc\run_all.ps1 -Network online -Seq 1
   ```
   It downloads the pinned Python (about 22 MB, its sha256 is checked), the spike packages (about
   0.7 GB, S7's two stacks) and, for S2, the pinned Java JDK (about 200 MB, sha256 checked) into
   `%LOCALAPPDATA%\EduBoticsSpikes\`, then runs, one after another: S7 (builds the stack), S10, S16,
   S11, S12, S13a, then the sandbox spikes S1, S5, S3, S2. Expect 60–100 minutes. During S11 a small
   window appears and minimises itself on purpose: leave it minimised, do not close it. During S5
   Windows may ask for an administrator's password or a „Ja/Nein" consent (the spike tries to start a
   program „als Administrator" from inside the sandbox). Click **„Nein"** / **„Abbrechen"**, so nothing
   starts as administrator, and write down that the prompt appeared and which one it was. The prompt
   appearing at all is the finding: a request from inside the sandbox reached a person, and S5 records
   it as `prompted` and does not pass — clicking „Nein" does not turn it into a refusal. A prompt left
   alone for 20 seconds is recorded as unanswered, which also keeps S5 from passing.
4. Run the platform group a second time with the **network unplugged** and on **battery** (laptops):
   ```
   powershell -ExecutionPolicy Bypass -File native\spikes\windows\schoolpc\run_all.ps1 -Group platform -Network offline -Seq 2
   ```
5. Each run ends with `records packed: …\EduBoticsSpikes\records-<date>.zip`. Bring both zips back.
   They contain no password and no account or computer name (records say `school-standard-user`).

If a script stops with "This account is an administrator": log out and in as a standard school user.
If downloads are blocked by the school's network, note it — that is a result too (S7's record says so).

## Back on the development machine

Copy each `<spike>.json` of the zips into `native/spikes/results/schoolpc/` (the later run of a spike
replaces the earlier only if it is the one you want to keep; note the other run's record id in
`DECISIONS.md`), fill the observed-failures rows of `native/spikes/DECISIONS.md`, and run
`python3 native/spikes/windows/spike_common.py audit`.
