# Bench runbook — native arm kit (spec B)

Bench-only tools for the owner. Nothing here is product code: the app never imports `native/bench`.
Every bar a script prints is a **proposal**; the owner approves or changes it at its gate, and the
approval is a sign-off file `native/bench/signoffs/<gate>-<n>.json` that the build session writes
only from an explicit owner message (appendix proofs §1.3). Records land in
`native/bench/records/phase1/<record_id>/` (`record.json` + `raw/*.csv.gz`); commit them. Every record
is checked against `schema/bench-record-1.json` before it is written (`lib/record.py`): the fields known at
the start (the rig arguments, the parameters) before anything is sent to the arm, so a typo stops the script
at once; a record that is still refused at the end is not written, its data is kept under
`records/phase1/_refused/` (ignored by git — not a record; tell the build session) and the script says where.

Two kinds of session: **the HAT** (sections 1–5: the `diag` firmware, B1, B3, S13c; spec B's B03; section 17: the
arm moving behind it, B4, B5, B10, HIL and the images for X1–X10; spec B's B09; sections 18 and 19: the motion gates and
the leader's; spec B's B17; section 20: B6 and X11 on the `bench` firmware, spec B's B16) and
**today's V1 on its plain adapter** (sections 6–15: RG-H1, B2, B7, B9, the VR checks, PULL-IN, PF-1; and on
today's WSL product X7 and the OMX's teleop lag; spec B's B02). The V1 scripts run today's driver code — its probe,
its torque-on guards, its floor and tower checks, its read tick and its goal writes — extracted from the driver
file and reused (`lib/driver_ast.py`, `lib/bench_arm.py`), so the bench behaves like the product; the one
re-typed piece, one iteration of the driver's write loop, is held byte-equal to that loop by a test.

## Start here: the sittings

Everything that is still to be measured is ordered into four sittings of two and a half to three and a half hours, each of which you can
break off after any step, a fifth that waits
for the leader arm, a sixth of an hour and three quarters that needs the HAT alone, any day after the first, a seventh for the collision
stop, in parts, with the build session's work between them, and an eighth for a second arm (section 20). Each has a page to print,
`native/bench/sittings/1.md` to `8.md`: what lies on the table, what is
plugged where, the steps with their minutes, what moves and how fast, what you should see, what to do if not, when to pull
the 12 V, what Ctrl+C does. The sections below explain the single programs. The programs make those pages
(`sitting.py 3 --page`): a page and a program cannot say different things.

Once, on the Docker machine: `native/bench/images.sh` builds the eight images the sittings need, and P7's updates, into
`native/bench/images/`; copy that folder to the bench PC. Then, on the bench PC, in the repository's folder:

```
python native/bench/sitting.py rig        (once: the arm, the ports, the supply)
python native/bench/sitting.py 1          (then 2, 3, 4, and the first part of 7; 6 any day after 1)
```

It says which step is next, prints the command and starts it when you type `go`. Before that it asks for what your hands have to do: the 12 V,
the plugs, SW1, which bag hangs on the claw, where the arm lies. One thing, one word, and only what is not so already; the page prints the same
list (`lib/before.py`). It flashes the board by itself. It knows from the records what is done for this arm and this build, so you can stop at any
point and go on another day; a step that was broken off is not done. When a step is not complete its last line says what to do, and it says „nothing failed" only
when that is so. A case in which this computer or its cable stood still tells nothing, neither good nor bad: the program runs it again by itself, up to three times.
Then it is „NOT MEASURED", which never counts as passed: close every other program, try another USB socket, take another computer. If it is the same there, the board
is the suspect, and it is one for the build session. A step that says STOP holds back every later one that rests on it.

**No servo answers?** No program calls that a fault of the arm: it asks whether the 12 V is on, SW1 stands right and the cable is in, and looks once more
when you type `again`.

**One build of the firmware is „now“**: the commit that ran last on this arm, whatever the image is called. When the board's firmware was built anew, what an image of the
build before measured counts no more. So always copy the whole folder `images/`, never one image.

**A servo, a cable or a screw of the arm was changed?** `python native/bench/sitting.py changed` notes it: from then on what
was measured before it answers nothing any more, and those steps come again.

**How every program asks.** What you typed before a question was printed answers nothing, nor does what comes in the first
half second after it. Before the arm moves, comes under power or is let go, the program says what moves, how far, how fast,
where you stand, what may lie under the arm and what Ctrl+C does in this program, and names a word (`Type x5 and Enter`):
only that word starts it. A question with `(y/n)` waits until you say one of the two.

1. **The limp arm** (nothing moves): the weight, the order and direction of the servos, the registers, the bus, the limp
   half of the checklist.
2. **The arm moves for the first time**, by today's driver: the first glides, how heavy it is for its own shoulder, two hours at HOME, three falls.
3. **The board moves the arm**: power, the checklist, the stops, then the motion gates X1, X2, X4, X5, X6, X9, X10.
4. **Load, force, noise, heat**: C1b, the claw's force, X8. SW1 is glued after it, never before.
5. **With the leader arm**: LEADER-LIMP, X12, V1-LAG, X3, B13. Until it is built, the values that wait for it stay open
   and `unmeasured.is_empty()` stays false: whether a release may go out without them is the owner's decision.
6. **The plug pulled in the middle of an update**: P7, fifty times. The board's other two update steps are at the end of sitting 1; the one for the
   way to the servos wants the owner's provisioning key on its medium (`sitting.py rig` asks where it is; Enter leaves it out).

Afterwards:

```
python native/bench/proposed_values.py --arm-serial V1-0001      what the records say of every open value; changes nothing
python native/bench/decisions.py --arm-serial V1-0001 --write    the drafts of O8, ACCELERATION and STOP_DISTANCE (decisions/)
```

A value is `keep` or `change` only when the data show it. `STOP`: they show that it cannot stay and nobody has another one.
`decide`: measured, and the limit is yours to set (how many centimetres the claw may run on after a stop,
D-20261224-stop-distance-after-the-bench: X5 prints the number in sitting 3, you tell the build session yours). `missing`,
`older than a change`, `unanswered`, `failed`, `not run`: no answer, and which program gives one.

The app's cameras have a runbook of their own: `CAMERAS.md` (spec C, C4-10).

## Safety, every session

- A hand near the 12 V switch. Nobody under or beside the arm's fall direction.
- The HAT is powered only through the XT60 with its inline fuse; its 5.5 × 2.5 mm jack and screw
  terminal stay empty (they are wired in parallel), its RS-485 terminal stays empty, and it is not
  mounted on a Raspberry Pi (main spec §6.2, the HAT's schematic).
- The arm is laid down at the end of every session.

## What you need

- A machine with Docker for the build (the pinned ESP-IDF image is pulled by digest the first time,
  about 13 GB).
- The bench PC (Windows 11): **Python 3.12** (exactly: numpy 1.26.4 has no Windows wheel for 3.13 or newer),
  then `python -m pip install pyserial esptool==5.6.0 numpy==1.26.4` (esptool 5.6.0 is the version in the pinned
  image, numpy the server image's; the sittings, the analysers and RG-H1's typed poses need it).
- HAT (A) #1, the V1 follower on its bus, the 12 V supply.
- For sections 6–15: the pilot V1 on its plain adapter (the Waveshare Bus Servo Adapter (A)); for the fall
  record and X7 the tower kit; for B7 and B9 a loose STS3215 and a loose STS3250; for OMX-LAG today's OMX
  rig; for PF-1 a digital force gauge with a peak hold, a vise or a stand with clamps for it, clamps for the arm's
  base, and a ruler.

## 1. Build the diag firmware

From the repository root, on the Docker machine:

```bash
native/firmware/hat_a/build.sh --variant diag --check-repro --map-check --check-key --qemu-vectors --scratch-key
```

It builds twice at two container paths and compares the bytes, checks that no radio library is
linked, that the compiled key lives in the app and not in the bootloader, and runs the guard vectors
on the ESP32 under QEMU. It must end with `repro: identical`, `map_check: pass`, `key_check: pass`,
`qemu_vectors: pass`, `config_check: pass`. The outputs are in `native/firmware/hat_a/build/diag/`;
`BUILD-MANIFEST.json` there records every outcome and the app's sha256 (pass it to the scripts as
`--image-sha256`). `--scratch-key` is right for `diag` until the owner's release public key is
committed: a `diag` image is flashed unsigned and never signed (owner R2).

## 2. Flash it onto HAT (A) #1 (unsigned, with esptool)

1. 12 V off. SW1 in the **ESP32** position. USB-C cable into the HAT's **ESP32** socket (the
   schematic's `Type_C2`; the other socket reaches the servo bus only with SW1 in its set-up
   position). Note the COM port Windows assigns (Device Manager → Ports).
2. Copy `native/firmware/hat_a/build/diag/` to the bench PC if the build ran elsewhere, and open a
   terminal in that folder.
3. The first time only, erase the factory firmware and its data:
   `python -m esptool --chip esp32 --port COM5 erase-flash`
4. Flash (esptool resets the ESP32 into its download mode through the HAT's auto-program circuit):
   ```
   python -m esptool --chip esp32 --port COM5 --baud 460800 --before default-reset --after hard-reset write-flash @flash_args
   ```
   `flash_args` holds the offsets (0x1000 bootloader, 0x10000 partition table, 0x17000 OTA data,
   0x20000 the app) and the flash settings (DIO, 40 MHz, 4 MB).
5. 12 V on. Quick check (also proves the link): `python native/bench/s13c_echo_latency.py --port COM5 --count 100`
   prints the firmware (`b<n>-diag`), the probe's verdict (`ok` with the arm connected and
   provisioned) and 100 round trips (it writes a small S13c record; keep it or delete its folder).

The diag firmware is read-only towards the arm: it never switches torque on and never writes a goal.
Its one write is bench B1's shapes 4 and 5: each servo's own `Acceleration` (register 41), read back
first and written unchanged. The arm stays limp throughout. The board answers PROBE about 0.2 s
after a reset (its read-only boot probe runs first); every reset gives it a new random `boot_id`.

## 3. B1 — bus timing (`b1_bus_timing.py`)

```
python native/bench/b1_bus_timing.py --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
```

Every shape, 10 000 cycles at 100 Hz (about 100 s each), first with the arm limp and resting, then
— the script asks — while you move the limp arm slowly by hand through its range for the whole run.
Proposed bars: shape 4 p99 ≤ 3.0 ms, shape 5 p99 ≤ 4.0 ms, corrupt replies below 10⁻⁴ of all
replies, no missed reply with every servo powered. Optional: a logic analyser on the bus line for 50
cycles (each servo's turnaround, the edge rise of the passive-high line); put its findings in
`--notes`. The board's own `t_first_byte` medians include one byte time (10 µs) and the UART's
latency; the analyser gives the edges exactly. DIAG_RESULT's histogram has 32 bins of 250 µs.

## 4. B3 — does opening the port reset the ESP32? (`b3_port_open_reset.py`, also spike S13b)

Run as a **standard (non-admin) Windows user**:

```
python native/bench/b3_port_open_reset.py --port COM5 --arm-serial V1-0001
```

1 000 open/close cycles with DTR and RTS deasserted before open (the arm link's way), then 1 000
with pyserial's defaults. A reset is a changed `boot_id`; the script also counts the cycles that
needed one EN pulse to leave the ROM download mode, and those that never answered. Proposed bar:
0 resets with the lines deasserted; with the defaults the count is recorded.

## 5. S13c — host link latency (`s13c_echo_latency.py`)

```
python native/bench/s13c_echo_latency.py --port COM5 --driver usbser --pc-model "<model>" --power mains
```

10 000 echoes of 64 bytes. Run it on the school PC and on the slowest laptop; if Windows installed
WCH's CH343SER driver for the port, run it once under each driver (`--driver`). Proposed bar:
p99 < 5 ms.

## 6. Today's V1 on its plain adapter — before every session

- **Give the adapter back to Windows first.** While EduBotics runs, usbipd attaches the adapter to WSL:
  Windows cannot open it, and the product's driver owns the bus — nothing else may master it. Stopping the
  environment („Umgebung stoppen") probably leaves it attached. So: close EduBotics, then run `wsl --shutdown`
  in a terminal (or unplug the adapter's USB cable and plug it in again). Then check that Device Manager shows
  it under „Anschlüsse (COM & LPT)" as a COM port (CH343, `1A86:55D3`), and pass that port to `--port`.
- Every script that touches hardware needs `--bench` (it refuses, and opens nothing, without it) and opens
  the port exclusively, with DTR and RTS low, the way the arm link does. On Windows a COM port opens once, so a
  second program gets „busy" before a byte is written; on a Linux or macOS bench host the lock is only advisory
  and the product's driver takes none: stop the product there first.
- **No V1 script drops the arm.** Its torque goes off only after you typed `limp` (from HOME the arm then tips forward: a
  hand under the forearm). On Ctrl+C and on an error the arm holds where it stands, the record is written, and the script
  says so, in capitals while a servo answers that it holds: a hand under the forearm, then the 12 V off. Nothing else lets
  it go; today's driver has no clock for it. RG-H1 (section 7) and PF-1 (section 15) ask for `limp` after a Ctrl+C at HOME
  too, where a fresh reading says so. A second Ctrl+C during a torque-off is caught and the torque-off is tried once more;
  if it fails the script says so in capitals: switch the 12 V off then, before touching the arm.
- **The last words are what the servos just said.** Every program reads their torque once more before its port closes, also
  one that switched nothing on: an arm stays under power from one program to the next. `THE ARM IS UNDER POWER ALREADY` at the
  start says so too, and where your hands would move the arm the program asks until every servo is off. A torque-off is read
  back and sent again. A program that ends beside a servo with torque does not end with exit code 0.
- **Never end a session by closing the terminal window**: Windows then ends the process within moments, and the arm stays
  under power. End it with Ctrl+C; if the window was closed anyway, a hand under the forearm and the 12 V off.
- During a hold, a line you type is kept with its time (a meter reading, a plug event).
- Pass the rig with every run: `--arm-serial V1-0001 --supply "12 V 10 A, XT60, 15 A fuse" --pc-model …
  --os-build … --cpu … --ram-gb … --power mains`. `--notes "…"` for anything else.

## 7. RG-H1 — the V1 holding HOME, 15 min and 2 h, and the limp fall (`rg_h1_hold_home.py`)

```
python native/bench/rg_h1_hold_home.py --bench --port COM7 --tower-kit --arm-serial V1-0001
```

The script first says what the arm will do and asks for its word (`hold`; for the falls alone `fall`):
nothing has been sent to the arm before that. Then it probes, reads each servo's protection registers,
energises and glides to HOME exactly as the product's activation does (the driver's floor check; with `--tower-kit`
its tower check too: mount the kit for the fall), then holds for 2 hours. Have the meter on the 12 V input: type its
current in amperes and Enter when the script asks (start, 15 minutes, end) — any line you type during the hold is
kept with its time. Ctrl+C ends the hold early; the record is still written (and fails the 2-hour bar).

Twice a second the script reads all six servos afresh, by the clock (the PC's performance counter: Python 3.12's
`time.monotonic` steps every 15.6 ms on Windows), and once a second it prints one line: the time held, then for each
servo its current (A), temperature (°C), load (% of the motor's duty) and flags (`-` for none; `torque_off` for a servo
that reset), then how far joints 2–4 are off their pose (rad). The first reading of that is the sag the arm settles to
under its load, C1b's measurement: it is recorded (`sag_rad.settled`), never judged. The reads go on while `Hold done`
waits for your answer.

```
   12 s | s1 0.02 A 30 °C 1 % - | s2 0.42 A 34 °C 25 % - | s3 1.17 A 36 °C 41 % - | s4 0.20 A 33 °C 12 % - | s5 0.01 A 30 °C 0 % - | s6 0.03 A 30 °C 2 % - | sag j2 +0.004 j3 -0.012 j4 +0.001 rad
```

A servo that does not answer reads `no reply` and is recorded as not read (never with an older reading); a hold
with fewer than 95 % of any servo's readings fresh fails. When a reading crosses one of C1b's stop rules, the
terminal beeps and prints `!!! STOP RULE CROSSED: … SWITCH THE 12 V OFF NOW …` naming the servo and the reading, at
once and then once a second while it lasts: put a hand under the forearm and switch the 12 V off. The stop rules,
for every servo:

- its current above 90 % of its own over-current trip (1.81 A: provisioning writes the same 2.0 A trip to every
  servo);
- its load above 90 % of its own overload threshold, read from the servo (`Overload_Torque` × `Max_Torque_Limit`:
  64 % on servos 1–5, 12 % on the claw), the quantity its overload protection trips on after 2 s;
- above 60 °C;
- an overload, over-current or voltage flag, or its voltage below 10.8 V;
- `Torque_Enable` 0: the servo reset (a brown-out) and holds nothing;
- no reading for a second, or the driver's bus-fault latch;
- joint 2, 3 or 4 moving more than 0.02 rad from where it settled (owner Q-RV1) — the hold gives way.

The script does not switch off or move by itself; it keeps recording, and every crossing fails the record. Once a
stop rule has crossed — in the hold or while `Hold done` waits — the script moves nothing more and switches nothing off
for the rest of the run (owner decision OQ-FV-1): no glide back to HOME, no question before a torque-off, no falls; it
ends with `THE ARM STAYS ENERGISED AFTER A STOP RULE …` and leaves the arm to the 12 V switch. Clicking into the window (which
pauses a Windows console's output) only delays the lines, never a glide or the record.

If the HOME glide is refused before the arm moved, from where it lay limp, the script switches the torque off and
then says what to do: lift the arm a little for the floor or the tower, or — when a joint reads outside its window
after the torque-on (section 14) — which joint to move and which way (the claw: open it a little). After three
refusals it ends, limp, with its record. A glide refused anywhere else, or stopped part-way (the driver halts the arm
when a servo stays silent for a second), ends the run as below, by where the arm is.

Then the limp fall, three times (HOME, the observation pose, a far reach at the zone's edge): the script
drives the arm there, tells you which way the driver expects it to fall, and waits. Start the 60 fps video,
put a hand **near, not on** the arm, nobody beside its fall direction, type `fall`: the torque goes off and
the fall is recorded. Answer whether it touched the tower kit, lay the arm forward on the table, press Enter, and type
`home` for the next one. `--part hold` or `--part fall` runs only one half. Proposed bars, for each of the six servos:
≤ 1.5 A, ≤ 60 °C, no overload, over-current or voltage flag, no unexpected Torque_Enable 0 over the 2 hours, at
least 95 % of its readings fresh, no stop rule crossed (`docs/KNOWN-ISSUES.md` names what the one current bar and the
60 °C leave open); the fall has no bar (you read it before signing off the idle torque-off). Keep the video with the
record's id.

**How it ends.** At HOME — read afresh at the end, within the driver's own 0.30 rad, never assumed because a glide
once got there — the record is written, then the script asks before the torque goes off (`The torque goes off next and
the arm falls limp where it stands…`), also after Ctrl+C or an error there; only `limp` lets the torque go off, so
support the arm or take the payload off first. Anywhere else (a pose other than HOME, a glide under way or stopped
part-way), every way out — Ctrl+C, an error, a glide back to HOME it refuses — leaves the arm energised and prints
`THE ARM STAYS ENERGISED AWAY FROM HOME …` (`THE ARM STAYS ENERGISED: no reading of the arm …` when it cannot read the
arm): a hand under the forearm, switch the 12 V off, lay the arm down. After a servo reset (`A SERVO RESET (…)`; the
end reads every servo once more before it asks, so a reset after the last sample is caught too) or a stop rule
(`THE ARM STAYS ENERGISED AFTER A STOP RULE …`) nothing glides any more and nothing is energised or switched off: support the arm,
switch the 12 V off; a new run energises it again through the driver's own torque-on. What it says there is read from
the servos: the capitals while one answers anything but „torque off", `No answer from servo(s) […]` when none does
(the 12 V you switched off), `the arm is limp` only when all six read their torque off. The record is always written
before the script stops: a Ctrl+C while it reads the arm or writes the record (up to a few seconds after a 2-hour hold,
with nothing new on the screen) is held until the `record:` line, then ends the script.

**C1b — a payload at the fingertip, at HOME and at the stretched pose.** `--pose` sets the hold's pose and
`--payload-g` the grams taped at the claw's fingertip; both go into the record. `--part fall` refuses them, and
`--part both` (the default) refuses a payload unless `--falls-with-payload` says the bag stays on for the falls (their
estimate is then printed too): a C1b run is `--part hold`.

- `home` (the default) is HOME. `stretched` is `(0, 1.5708, 2.85, −1.2792, 0)` with the claw at 0.90: the upper arm
  upright, the elbow nearly straight, the claw level, its tip 0.28 m in front of joint 1 and 0.46 m above the table.
  It loads the shoulder (servo 2) where HOME loads the elbow (servo 3): with 100 g the CAD weight calculation puts
  joint 2 at 48 % of its rated torque, joint 3 at 37 % and joint 4 at 34 % (at HOME: 34 %, 77 % and 34 %), and
  below 60 % even with every link at its heaviest CAD mass and the arm sagged by the V1's design droop; the
  script's `STRETCHED_BUDGET` lists 0, 20, 50 and 100 g.
- Before anything is sent to the arm the script prints, between two lines of `=`, the pose, the payload and each
  joint's estimated holding torque with its share of the servo's rated torque, and a `WARNING` naming every joint
  above 60 % (HOME with 100 g names joint 3). The warning refuses nothing: the stop rules watch the real currents.
- `far` is the falls' far reach, straight ahead: by the drawing the shoulder holds 81 % of its rated torque there, 92 % with 50 g.
- Five numbers instead of a name hold any pose: joints 1–5 in radians, `--pose 0 1.3 2.3 -1.0 0`. Its question asks
  you to check it and its estimate. A typed pose needs numpy on the bench PC (`python -m pip install numpy==1.26.4`):
  the server's self-collision model judges it.
- Every pose is asked about once after its estimate: `hold` goes on, Ctrl+C stops before anything is sent.
- Every pose is judged before anything is sent to the arm; a refused one stops the script with the reason. Each joint
  lies inside the driver's limits and clear of its goal edge margin, every link box stays at least 20 mm above the
  table on the way from HOME (the driver's box model), and with `--tower-kit` the driver's tower check passes the move;
  a typed pose's way from HOME also keeps every two links of the arm apart (the server's self-collision model).
- The script glides to HOME as always, then to the pose along a program move's path (2.5 s), and holds it with the
  reads, the live lines and the record above. After `Hold done` it asks for `home` and glides back (the driver's own glide and
  checks) and ends as at HOME: it asks, then the torque goes off and the arm tips forward from HOME. After a stop rule
  it does not glide back: the arm stays at the pose, energised, for the 12 V switch.
- If that glide back is refused, or anything ends the script while the arm is away from HOME, the script does **not**
  switch the torque off there (the arm would drop from there): it says so in capitals, writes the record and leaves
  the arm holding. Put a hand under the forearm and switch the 12 V off, then lay the arm down as the script says.
- If the glide to the pose is refused, the arm is still at HOME: the script ends there as after a hold (the record,
  the question, then the torque off), and the record names the refusal.

Run C1b so (the verifier's instructions, VERIFY-RV-P15 §7, as that round's fixes and the final verification's leave them):

1. Close EduBotics, run `wsl --shutdown`, and check that Device Manager shows the CH343 under „Anschlüsse (COM &
   LPT)". A hand stays at the 12 V switch for the whole session.
2. For 0, 20, 50 and 100 g in that order (the arm cool again after RG-H1), run
   `python native/bench/rg_h1_hold_home.py --bench --port COMx --arm-serial V1-0001 --part hold --hold-s 120 --pose home --payload-g <g>`,
   with `--tower-kit` when the kit is mounted; then the same four with `--pose stretched`.
3. Read the estimate block. At `Type hold and Enter to start…`, a hand at the 12 V switch, then `hold`.
4. On `STOP RULE CROSSED`: a hand under the forearm, switch the 12 V off, then press Ctrl+C once to end the script (it
   cannot see the switch) and wait for the `record:` line; a second Ctrl+C is held until the record is written (keep
   `--records-dir` on a local disk, as the default is: a write hanging on a network share keeps it held, and then
   only closing the window ends the script). It
   then says `No answer from servo(s) […]`: expected. Do not run the next weight, and after a stop at HOME do not run
   the stretched pose (the owner's C1b sheet).
5. At `Hold done`, type the meter's current and Enter (the reads and the stop rules go on while it waits). At the
   stretched pose it then asks for `home`, the glide back: hands clear, and watch it arrive. If a `STOP RULE CROSSED`
   line appeared, follow instruction 4 instead: after a stop rule the script glides nothing back and switches nothing
   off, whatever you answer.
6. At `The torque goes off next…` (asked only when a fresh reading puts the arm at HOME and no reset or stop rule came),
   first look: the arm stands at HOME and no `[FEHLER]` line appeared since `Hold done` → support the forearm and the
   claw, then type `limp`. Otherwise do not type it yet: a hand under the forearm, switch the 12 V off, then `limp`, and
   write in the notes what you saw.
7. On `THE ARM STAYS ENERGISED…` (after a stop rule too) or `A SERVO RESET…`: a hand under the forearm, switch the
   12 V off, lay the arm down forward on the table, then press Enter. A `No answer from servo(s) […]` after that is
   expected.
8. A run is failed, whatever `verdict by script` says, if it printed a `[FEHLER]` line, a `no reply` in a live line or
   `STOP RULE CROSSED`. Do not go on to the next weight then.

Session C1 (the 2-hour hold and the falls, no payload) is one run, `--part both`, the default; instructions 1 and 3–8
apply to its hold. After a stop rule or a reset in the hold the falls do not run: the run ends there, energised, and
instruction 7 applies.

## 8. B2 — power (`b2_power.py`)

```
python native/bench/b2_power.py --bench --port COM7 --profile stress --arm-serial V1-0001
python native/bench/b2_power.py --bench --port COM7 --profile blocked --joint 3 --b2b-p999-a <B2b's p99.9>
python native/bench/b2_power.py --bench --port COM7 --profile leader-hotplug
```

- `stress` (B2b): 10 minutes of moves through every joint and the claw (each a program leg's path, sent
  whole). If a servo resets or stops answering, the stress stops at once: the arm holds where it is, no
  further move starts, and the record says where it stopped. Watch the meter and the IR thermometer; the
  script says before that and before every other motion what the arm will do, and asks at the end for the input current's p99.9 (or peak), the supply's rated current (its label) and
  the connector's temperature rise. Bars: no servo reset, every servo ≥ 10.8 V, supply rating ≥ 1.25 × p99.9
  (≥ 8 A), rise ≤ 30 K; a value not entered fails its bar.
- `blocked` (B2c): fix a padded block so joint 2 or 3 (`--joint`, `--direction`) is stopped within 0.4 rad;
  the script asks before it moves, drives slowly into it, watches the blocked servo every tick for the move and
  5 s more, then asks before it switches the torque off. Bars: no other servo resets, and the joint really was
  blocked (it ended at least 0.05 rad short of its target — without the block in place the run fails); the
  fuse proposal is the next standard value ≥ 1.5 × B2b's p99.9 and below the XT60's 60 A.
- `leader-hotplug` (B2d, needs the leader): the follower holds HOME; plug and unplug the leader's USB and
  12 V 10 times, typing `plug` or `unplug` and Enter at each. Bars: no follower reset, dip ≤ 0.5 V.

## 9. B7 — does a goal write energise a limp servo? (`b7_goal_write_autotorque.py`)

One **loose** servo alone on the adapter, nothing on its horn (the script refuses anything else — never the
assembled arm). Run it once with the STS3215, once with the STS3250:

```
python native/bench/b7_goal_write_autotorque.py --bench --port COM7 --arm-serial loose-STS3215
```

It writes the driver's seed block while the servo is limp, then narrows the servo's position window (the
one EEPROM write of the bench, not locked, restored at the end) and writes a goal outside it; it reads
Torque_Enable each time. The answer (`off`, `out_of_window` or `always`) goes into the bus simulator.

## 10. B9 — the register dump (`b9_register_dump.py`)

Read only. Plug in both HAT sockets and the adapter first (their USB descriptors are recorded):

```
python native/bench/b9_register_dump.py --bench --port COM7 --servos loose --arm-serial factory-STS3215
python native/bench/b9_register_dump.py --bench --port COM7 --servos loose --arm-serial factory-STS3250
python native/bench/b9_register_dump.py --bench --port COM7 --servos arm --arm-serial V1-0001 --hat-port COM5
```

`--hat-port` adds `esptool chip-id` and `flash-id` of the HAT (it resets the ESP32 into its download mode
and back).

## 11. VR — the V1's hardware facts (`vr_checks.py`)

The arm stays limp. `docs/v1-hardware-bringup.md` says what each gate expects.

```
python native/bench/vr_checks.py --bench --port COM7 --gate VR1 --gate VR3 --arm-serial V1-0001
python native/bench/vr_checks.py --bench --port COM7 --gate VR4 --arm-serial V1-0001     # arm on the jig
python native/bench/vr_checks.py --bench --port COM7 --gate VR9 --gate VR11 --gate VR16 --arm-serial V1-0001
python native/bench/vr_checks.py --manual VR6 --arm-serial V1-0001
python native/bench/vr_checks.py --bench --kit --arm-serial V1-0002                     # the last check of a kit
```

- `--kit` belongs to `KIT-ASSEMBLY.md`, the page by which a kit for a school is set up (and one of its servos swapped later). It finds
  the ports itself, restarts the board and writes the record KIT-ASSEMBLY once everything is right.
- VR1 + VR3: for each joint the script says which way to turn it by hand, about 20°, and waits until it has: no key is
  pressed. It records which servo moved (the order) and whether its tick rose (the sign). A turn that does not fit is asked
  for once more before it counts, since a hand slips.
- VR4: the provisioning tool's `--dry-run`, through the bench's bus (it refuses any write), beside each
  servo's current window.
- VR9 (caliper: joint 1's axis above the table), VR11 (joint 4 jogged to ±110° in Roboter Studio — under the
  product, so run that first), VR16 (open the limp claw by hand to about half and hold it; the script reads
  the servo, you read both blades by protractor).
- `--manual S-CAM-9`: the brightness at which the tower camera loses a tag (`CAMERAS.md`, row B19); no arm is needed for it.
- `--manual VR5|VR6|VR7|VR8|VR10|VR12|VR13|VR14|VR15`: a gate you ran under today's product; enter its outcome
  and values.

## 12. X7 — program moves next to the camera tower, on today's product (`x7/`)

The V1 with the tower kit installed and a valid arm check (or the camera-only record — note which), in
today's WSL product. Nothing here changes the product; the recorder only listens.

1. In Roboter Studio open a new Blockly program and load `native/bench/x7/x7_legs.json` with „Importieren":
   HOME, the observation pose by „Solange Würfel sichtbar" over an **empty** table, the claw opened and
   closed, and ten „bewege zu" Positions at the research's hover targets (the legs of
   `sim/program_path2.py`). Save it.
2. Copy the bench into the server container (from WSL, the repository's folder; for example):
   `wsl -d EduBotics -- docker cp /mnt/c/<path-to-repo>/native/bench physical_ai_server:/tmp/edubotics-bench`
3. Start the recorder, then the program at the run bar's tempo 1; Ctrl+C after the program ended:
   ```
   wsl -d EduBotics -- docker exec -it physical_ai_server bash -lc 'source /opt/ros/jazzy/setup.bash && \
       source /root/ros2_ws/install/setup.bash && \
       python3 /tmp/edubotics-bench/x7/x7_record.py --out /tmp/x7/tempo1 --tempo 1'
   ```
   Again with tempo 2 (`--out /tmp/x7/tempo2 --tempo 2`). Hand near the 12 V switch throughout.
4. Copy the recordings out (`docker cp physical_ai_server:/tmp/x7 …`) and analyse them where numpy 1.26 is,
   with this repository checked out at the release the robot runs:
   ```
   python native/bench/x7/x7_analyze.py x7/tempo1 x7/tempo2 --calibration arm_check --arm-serial V1-0001
   ```
   Proposed bar: on every leg `d_min` ≥ −1.0 mm and `sweep` ≤ 13 mm (the research predicts tempo 1 passes,
   tempo 2 fails). A refusal by the product's own tower guard during the program is a result too — note it.

## 13. OMX-LAG — the OMX's teleop lag, the baseline (`omx/record_teleop_pair.py`, `teleop_lag.py`)

On today's OMX rig with today's product: activate the robot, copy the bench in as in X7 step 2, then three
runs of 60 s of free teleop, every joint through at least 0.5 rad:

```
wsl -d EduBotics -- docker exec -it physical_ai_server bash -lc 'source /opt/ros/jazzy/setup.bash && \
    python3 /tmp/edubotics-bench/omx/record_teleop_pair.py --out /tmp/omx-lag/run1 --seconds 60'
python native/bench/teleop_lag.py omx-lag/run1 omx-lag/run2 omx-lag/run3 --arm-serial OMX-01 --pc-model "…"
```

No bar: the per-joint lag, its median over the joints and the p95 are the baseline the V1's is judged against.

## 14. PULL-IN — a joint left outside its window after the torque-on (`pull_in_check.py`)

Why: a limp joint can rest a few ticks outside its EEPROM window against a hard stop (the claw squeezed shut,
joint 2 laid back on its stop). The torque-on pulls it in, but a servo stops within its dead zone of its target
(registers 26/27; provisioning never writes them, the factory value is 1 tick), so it may end **one tick
outside** the window. The driver's tower check judges a start up to 4 ticks outside its window where it is
(`TOWER_WINDOW_TOLERANCE_TICKS`), so the factory dead zone passes; a joint left farther outside makes it refuse
the activation glide („die Lage des Arms kann gerade nicht beurteilt werden"). This step measures how far
outside the real servos stop. Do it before RG-H1's falls, with or without the tower kit mounted (the check is
the driver's, against the tower's contract place).

```
python native/bench/pull_in_check.py --bench --port COM7 --arm-serial V1-0001
```

1. When asked, close the claw fully by hand and let it rest squeezed shut; nothing else touches the arm. Enter, hands away,
   then `home`: the script energises (Goal = Present, the driver's way), lets the driver's pull-in wait run, and asks the
   driver's tower check. A clear verdict glides to HOME (the activation glide: hand near the 12 V switch).
2. It asks before the torque goes off; support the arm, then `limp`.
3. When asked, lay joint 2 back onto its rear stop by hand (the upper arm leaning back) and let it rest; Enter (`s` if it
   cannot reach that stop), hands away, then `home`. The same measurement follows.

What the record holds, and what to look at: every servo's dead zone (registers 26 and 27); per case each
joint's tick and how many ticks it lies outside its window **before** the torque-on and **after the pull-in**
(the reading the tower check judged), the goal each servo held after the torque-on, and the verdict (`clear`,
`unjudgeable`, `refused`, `floor_refused`). `outside_after_pull_in` lists every joint still outside after the
pull-in: an entry more than 4 ticks outside is the product risk, measured. No bar — tell the build session the result; changing
the driver is your decision.

## 15. PF-1 — the V1's quasi-static pinch force (`pf1_pinch_force.py`)

Why: the V1's servos may push with up to 80 % of their stall torque (`Max_Torque_Limit` 800, the claw's 150,
written at provisioning), and a finger caught where the arm closes on itself takes that force. PF-1 measures it at
three places — between the claw's blades, where the forearm folds down in front of the upper arm (joint 3), where the
upper arm leans toward the base (joint 2) — with a digital force gauge, at today's EEPROM, beside the servo's own
readings. It proposes no bar: you compare the forces with the reference you choose (ISO/TS 15066 Annex A's
quasi-static values are an adult's; 140 N for a hand or a finger is the figure usually quoted) and decide whether
provisioning writes a lower `Max_Torque` per joint (P14b).

```
python native/bench/pf1_pinch_force.py --bench --port COM7 --point claw --arm-serial V1-0001 --gauge "<model>, <range> N, <resolution> N"
```

One `--point` a run (`claw`, `elbow`, `shoulder`). The script asks once before anything is sent, then probes, reads
each servo's protection registers, energises and glides to HOME as the product's activation does (with `--tower-kit`
the driver's tower check too), and drives a program move to the point's start pose, the gap open. Only the closing
joint moves after that:

- `claw`: the arm at HOME, the claw open; it closes toward 0.05 rad, the product's own close.
- `elbow`: the upper arm upright, the forearm level forward, the claw tilted back; the forearm swings down in front
  of the upper arm, at most to 44° below level.
- `shoulder`: the upper arm upright, the forearm raised, the claw tilted back; the upper arm leans forward toward
  the base, at most 13°.

**The torque-limited press.** The script presses at `--levels` (3) values of the pressing servo's `Torque_Limit` —
register 48, RAM, in 0.1 % of the motor's duty, the vendor's „Torque limit": the servo outputs no more —, each
`--repeats` (1) times, the top one first. The levels lie evenly between twice the largest load the joint holds over
the close (the CAD weight calculation's gravity, scaled by what the servo measures holding the start pose, never
below the vendor's stall torque) and the lower of 80 % of the servo's overload threshold (under the stop rule's
90 %) and the load that draws 80 % of its over-current trip (by the current per per mille it shows holding the start
pose); a point with no room between them presses nothing and the run says so. The first close's free travel measures
the load the joint needs to turn (its gears' friction, and at the claw nothing else), and the other levels are spread
again above twice it: a level under it would stall in free air and call that contact. Each close: the level written and
read back; the gap closes slowly (at most 0.03 rad/s, a few millimetres a second at the gauge; up to about a minute)
from the goals the servos hold, with the driver's own goal writes; contact is where the joint stops following its goal;
the push stops — the servo then holds its last goal, pressed on the gauge — when its load reaches the level, at 80 % of
its trip, when its goal runs 0.05 rad ahead of the joint (no goal ever runs further: if the gauge slips, the farthest
corner of the arm moves at most 30 mm), at the limit (no gauge in the gap), at twice the close's time, or after two
readings missed in a row. Then 3 s held (a contact longer than 0.5 s counts as quasi-static, a clamping). Then the arm
backs off to the start still at the level, begun at the goals the servos hold — the level is at least twice what the
joint holds over the close, which the way back retraces, so it lifts the arm (1.5 times what it needs with every link
a quarter heavier) —, and the pressing joint (the claw too) must read at the start, within twice its readings' jitter
and the sag it showed there, and free there: its load at most 80 % of the level on two steady readings, since a block
inside that tolerance would get the whole cap; only then the servo's `Torque_Limit` goes back to its
`Max_Torque_Limit` and is read back, and the script asks for the gauge's peak. A way back that something stops pushes
on it with no more than the level just pressed: the run ends with the arm energised and the limit left at the level,
said in capitals. One line
a second shows the time, the joint, how far its goal leads it, its load against its limit, its current and
temperature; a load read above the level the servo read back is said in capitals at once and counted.

The stop rules are RG-H1's (section 7), on every reading of the close and the hold: a current above 90 % of the trip, a
load above 90 % of the servo's own overload threshold, above 60 °C, a voltage below 10.8 V, any status flag,
`Torque_Enable` other than 1 (a reset), no reading for a second, the driver's bus-fault latch. On one the terminal beeps
`!!! STOP RULE CROSSED …` with where to hold the arm at this point, the push stops where it is, and nothing is written,
moved or switched off any more: no release, no next close, no glide home, no question before a torque-off, and the
pressing servo's `Torque_Limit` stays at the level, which the end says in capitals. The 12 V power cycle you make then
restores it (the servo copies `Max_Torque_Limit` from its EEPROM into `Torque_Limit` at power-up — the vendor's memory
table; unproven on a servo until B9). After a reset, or a way back that did not reach the start, the same. A Ctrl+C,
an error or the end of the keyboard's input in the close or the hold lets the press off first — the goal set to a
steady reading and read back; half a second later the load well under the level (at most 80 % of it, so the loop is
not at its cap) and the joint no further into the close, while backing away from the gauge as it springs back is
accepted up to the press's lead — and then restores the limit; a servo that cannot be let off or written so (no
answer, its torque not on, a load still near its level, a joint pushed on or pulled back) is named in capitals and left
to the same power cycle.

The end is RG-H1's: at HOME, read afresh after the driver's HOME glide, the record is written, then the question before
the torque goes off, and only `limp` lets it go off; anywhere else (mid-press, at a start pose, a glide back that stops
on something), after a reset or a stop rule, every way out leaves the arm energised and says so in capitals, with
where to hold the arm at this point. A Ctrl+C while the end reads the arm or writes the record is held until the
`record:` line.

Run it so:

1. Close EduBotics, run `wsl --shutdown`, and check that Device Manager shows the CH343 under „Anschlüsse (COM &
   LPT)". A hand stays at the 12 V switch for the whole session; nobody else near the arm.
2. Clamp the arm's base to the table: the press pushes the arm, and an arm that slides or tips reads wrong and can
   fall. Set the gauge to newtons and its peak mode („P", „Peak"); its model, range and resolution go into `--gauge`.
3. Run `python native/bench/pf1_pinch_force.py --bench --port COMx --arm-serial V1-0001 --point claw --gauge "…"`,
   with `--tower-kit` when the kit is mounted. Read the block between the two lines of `=`. At `Type pinch and Enter…`,
   a hand at the 12 V switch, then `pinch`.
4. At the setup question (`Claw: …`, `Elbow: …`, `Shoulder: …`) fix the gauge where it says, in a vise or clamped to a
   stand on the table — never in your hand. Where along the arm, with the head about 10 mm off the face: at the
   shoulder 80 to 120 mm above the shoulder axis (below about 51 mm the close ends before it presses, and the forearm
   meets a gauge from about 140 mm); at the elbow 20 to 200 mm from the elbow axis, as near the elbow as it fits (from
   about 220 mm the wrist is next to it); at the claw on the driven blade at least 15 mm from its pivot. Every place
   in these ranges leaves at least 0.1 rad of the close — twice what its push needs — after contact. Bring the stand in from the side and set its height from beside the arm:
   your fingers never go between the gauge head and the arm, and never under the energised arm where it would fall. The
   head about 10 mm from the face that closes, its axis along that face's motion; only the head may touch the arm (at
   the claw the other blade turns with the driven one — they are geared — and must not touch the gauge). Hands clear,
   then Enter.
5. At `The lever:` measure with a ruler from the closing joint's axis (at the claw: the pivot of the blade on the
   head) to the centre of the gauge's head; type the millimetres and Enter. At `The contact area:` type the area of the
   head's face that touches the arm in mm² (a flat round head of 10 mm: 79), Enter.
6. At `Close 1 of 3 at … per mille …` zero the gauge, peak mode on, hands clear, a hand at the 12 V switch, then Enter.
   Watch the close; after the 3 s press the arm backs off to the start.
7. At `Close 1: the gauge's peak…` read the peak, type it in newtons (`41.5` or `41,5`), Enter. Steps 6 and 7 again
   for the next levels (after the first close a line may give new ones: the joint's own friction raised the lowest).
8. At `Done: take the gauge …` take the gauge and its holder out of the arm's way from the side, hands clear, then
   Enter: the arm glides back to HOME. Watch it arrive.
9. At `The torque goes off next…` (asked only when a fresh reading puts the arm at HOME and no reset or stop rule
   came): a hand under the forearm near the elbow, then `limp`.
10. On `STOP RULE CROSSED` hold the arm where the point says, never between the arm and the gauge — at the claw a hand
    under the forearm near the elbow; at the elbow the forearm from above near the wrist; at the shoulder the upper arm
    from behind at the elbow — and switch the 12 V off; then type the gauge's peak at the question (or just Enter) and
    wait for the `record:` line. Do not run the next point; tell the build session.
11. On `THE ARM STAYS ENERGISED…` or `A SERVO RESET…`: hold the arm as in step 10, switch the 12 V off, lay the arm
    down forward on the table, then Enter. A `No answer from servo(s) […]` after that is expected.
12. The three points one after the other, the arm cool again in between (each line shows the servo's temperature):
    `--point claw`, `--point elbow`, `--point shoulder`.

What to expect, and the gauge to buy: at the servo's cap the claw's 0.44 N·m (the STS3215's 2.94 N·m stall torque × its
150 per mille) gives 7–22 N through a blade at a 20–60 mm lever; the elbow's 3.9 N·m (the STS3250's 4.9 N·m × 800 per
mille), plus about 0.7 N·m of the forearm's weight, about 130 N at a 30 mm lever and 46 N at 100 mm; the shoulder's 3.9
N·m plus about 0.4 N·m, about 86 N at 50 mm and 29 N at 150 mm. The presses themselves stay under the cap (about 30–60 %
of it), so they read roughly half of that. A push gauge of 200 N with 0.1 N resolution and a peak hold covers every
point (its accuracy, often ±0.5 % of the range, is then ±1 N); for the claw a 50 N gauge reads four times finer.

What the record holds, per close: the level (per mille, and its share of `Max_Torque_Limit`), what was written into
`Torque_Limit`, read back and restored; why the push stopped (`saturated`, `current`, `stall`, `limit`, `time`, `unread`,
`stop_rule`, `reset`, `refused`, `unsteady`, `limit_not_set`); the steady reading it began from; contact (where, the load
then); the servo when the push stopped; the stall evidence (the lead's growth, how far the joint and its goal moved over
the push's last half second); the hold; the readings of a load above the level (`load_above_limit_samples`); the
let-off's goal; the press the servo measured (`press_permille`, the hold's median load) and its share of
`Max_Torque_Limit`; gravity's torque at contact in the closing direction (`gravity_closing_nm_cad`, the CAD masses;
positive helps the close); the peak you typed, the torque it makes with the lever and the pressure with the area. For
the session: the load the joint needed to turn in the first close's free travel (`free_close_load_permille`), the
servo's minimum starting torque (register 24, `min_starting_torque_permille`), the sag it showed at the start and the
rest tolerance from it. Across the closes: a straight line of the force against the press (slope, intercept, each
close's residual), extrapolated to `Max_Torque_Limit` with its prediction's standard error (`at_max_torque_limit_se_n`,
from three levels on), and with the lever to a torque; the force at the load that draws the trip current
(`at_trip_current_n`, by the current per per mille the holds showed); the presses' span (`spread`), flagged under 1.3
times (`spread_ok`, `note`). Every reading is in `raw/press.csv.gz`, the stop rules crossed in `raw/stop_rules.csv.gz`;
the thresholds, the levels' basis and each servo's protection registers beside them.

Reading it: the force at another lever d′ is the peak × lever / d′ (larger nearer the joint). The line's intercept holds
gravity's share at contact (the same at every level, since the gauge stays put) and the gears' friction, so the
extrapolation to the cap is the line's, never one press scaled; it is a projection beyond the pressed loads
(`extrapolated_from_permille` says how far; under 1.3 times of span the gauge's noise is multiplied many times, and
the standard error says how much), and a program presses at the cap only until the servo's overload protection cuts in
after its protection time (2 s in the vendor's table; each servo's own is in the record). Above 2 s the STS3250 is
bounded by its 2.0 A over-current trip, about 480 per mille at its stall current's 4.2 mA per mille, under its cap:
`at_trip_current_n` is the force there. The elbow's levels at 4.2 mA per mille (303 to 383 per mille) span only about
1.26 times, so its fit usually carries the narrow-span flag: its prediction error is reported, not refused. At the claw the reading is the servo's whole torque through one
blade: the upper bound. A finger held between both blades feels about τ / (r1 + 0.947 r2) from each (r1, r2 the two
blades' levers; the blades are geared 18:19), about half; a finger-sized load cell between both blades would measure it
directly. The gauge is rigid (DGUV's „hard" configuration): at a given servo output the quasi-static force does not
depend on the gauge's stiffness; the force of an impact would, and PF-1 does not measure impacts.

## 16. LEADER-LIMP — is the leader limp? (`leader_limp_check.py`)

Why: the leader is only a sensor. Its six servos get `Max_Torque_Limit` 0, so that even a torque switched on
gives no output. This step proves that a real servo does that.

The leader runs on its **own plain adapter with its own 6 V supply**. A 12 V supply must never reach it (its
servos are 7.4 V parts); a follower on the plain adapter takes 12 V on the same barrel plug. `--role leader`,
`limp-loose`, `assign-id` to a leader id and the script refuse a supply outside 5.0–8.4 V. Unplug the follower's
adapter.

**One servo at a time.** `assign-id` and `limp-loose` refuse when a second servo answers. They cannot see two new
servos with one id at the same position (both answer alike, and a servo has no serial number to read): connect
one only.

**Samples, before a set is ordered** (one loose C001, C044 and C046; nothing on the horn, one servo alone on the
adapter at 6 V, the same steps for each; the id is 11 for the C001, 12 for the C044, 13 for the C046):

1. Its own id: `python tools/feetech_provision.py assign-id --port COM7 --from 1 --to 11` (a sample that reports
   another model than 777 keeps its id 1: tell the build session).
2. Its registers: `python native/bench/b9_register_dump.py --bench --port COM7 --servos loose --arm-serial C001-sample`
   (model, firmware, the voltage limits 14/15).
3. The force it takes to turn it, on a new servo (its torque is off): your spring gauge, 100 mm arm. Enter it in
   a record: `python native/bench/vr_checks.py --manual LEADER-SAMPLES --arm-serial C001-sample`
4. `python tools/feetech_provision.py limp-loose --port COM7 --id 11` — writes `Max_Torque_Limit` 0 and nothing
   else (it refuses a provisioned servo). Switch the supply off and on.
5. `python native/bench/leader_limp_check.py --bench --port COM7 --ids 11 --arm-serial C001-sample --supply "6 V 2 A"`

**The built leader**:

1. Before assembly, each new servo alone on the adapter gets its id (11 to 16, the claw 16):
   `python tools/feetech_provision.py assign-id --port COM7 --from 1 --to 11`
2. Assembled and jigged like the follower (every joint at its zero, the claw closed), all six on the leader's
   adapter: `python tools/feetech_provision.py --role leader --port COM7 --serial V1L-0001`. The record is
   `tools/v1_records/V1L-0001-leader.json`.
3. Switch the leader's supply off and on once (the RAM torque limit copies register 16 only then).
4. `python native/bench/leader_limp_check.py --bench --port COM7 --arm-serial V1L-0001 --supply "6 V 2 A"`

The script reads first and writes nothing unless every servo answers on a leader supply with torque off and
`Max_Torque_Limit` 0. Then, per joint: move it by hand through its window with the torque off, hold it near the
middle, move it again with the torque on, and say whether it resisted (y/n). If register 48 is not 0 the script
says so before that move: the joint may hold, do not force it. It ends with the torque off, and records what was
measured also when it ends early.

Proposed bar: register 48 reads 0; `Torque_Enable` reads 0 throughout the first move and 1 throughout the second
(otherwise nothing was tested); the second move covers ≥ 80 % of the window; `Present_Load` with the torque on at most 2 % above the floor with it off;
no felt resistance. If it fails, tell the build session which way:

- a joint resists although register 48 reads 0: the servo does not take a zero limit as "no output";
- register 48 is not 0 after the power cycle while every joint still follows the hand: register 16 alone caps
  the output.

Either changes what the arm link checks (spec B, appendix proofs §2).

## 17. The arm behind the HAT — B4, B5, B10, HIL, and the images for the motion gates

These programs move the V1 through the board's own kernel. What they need before the first one:

- HAT (A) #1 between the PC and the V1's bus, SW1 in the **ESP32** position, USB-C in the HAT's **ESP32** socket, the
  arm provisioned (the probe must say `ok`), the 12 V supply on.
- **The camera tower taken off.** The programs check their paths against the table, not against the tower.
- The **`prod`** image, the one that ships (B4 and HIL refuse any other; B5 takes `bench` too):

  ```bash
  native/firmware/hat_a/build.sh --variant prod --scratch-key --check-repro --map-check --check-key --qemu-vectors --qemu-board
  ```

  It must end with every line `pass` / `identical`. Flash it as in section 2 from `build/prod/`. (`--scratch-key` until
  the owner's release public key is committed: then without it.)

Every one of them says what will move and asks for its word, glides to HOME as the product does, writes its record
(`records/phase1/<gate>-…`) and asks again before the torque goes off (`limp`). **If a program stops early or you press Ctrl+C, the
arm keeps standing**: it says `THE ARM IS STILL ENERGISED …`; put a hand under the forearm and switch the 12 V off, or
let it fall limp by itself 300 s later. The same rule runs while a program waits for you: a question that begins with
`(The arm is under power …)` gives you 5 minutes, then the arm falls by itself, and a later answer ends that case as `not
done`. All of this needs SW1 in the **ESP32** position: with SW1 away the board reaches no servo, and only the 12 V switch
lets the arm go. So SW1 moves only beside a limp arm. `verdict by script` is `pass` only when every case of the program ran.

```
python native/bench/b4_link_loss.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
python native/bench/b5_stall_smoothness.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
python native/bench/b10_seam.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
python native/bench/hil_checklist.py --bench --port COM5 --servo-port COM6 --arm-serial V1-0001 --image-sha256 <app sha256>
```

What every program judges besides its own question: each joint follows its goal and rests at it, within what a good arm
does (`lib/hat_bars.py`; about 1 degree at rest, up to 23 degrees behind at the roll's fastest). These limits come from the
driver, the tower protection and a simulated servo, and nobody has measured them. How low an arm may hang has one answer for every program: until X2 has
measured this arm, what the tower protection itself counts on at most (2.6 times its design; at HOME 42 ticks at the elbow, and 12 for a servo at
rest); after it, this arm's own number and a quarter. „The arm hangs low“ is therefore no fault of the board: the tower protection counts on less than
this arm needs. A joint past the end of its position map is never energised: the program names it and how many degrees it is past.

- **B4 — the computer is gone** (about 6 minutes; film it at 60 fps). A 3 s glide and an 8 s replay, each with the
  program's host killed, the USB cable pulled (you do that when it asks: pull **as soon as the arm moves**, plug it back in
  within a few seconds, press Enter; the arm glides on only after your word), and suspended for 0.2, 0.5, 1 and 2 s; then a setpoint stream, 15 s of heartbeats
  alone, and silence. Then twelve more stops out of the glide: 21 in all, so that a board that is late one time in five gets
  through once in 100, and one that is late one time in ten about once in nine. Bars: the stop begins in the hundredth cycle after the one that took the last heartbeat (1.0 s) or in
  the next, and not in every stop in the next. Both moments are the board's own: the program falls silent only once a STATE has
  shown it the cycle, so a computer that hangs changes nothing. The arm brakes as long as it should, does not move again
  (3 ticks), and a pause under a second changes no goal. `--cases glide:kill,setpoint` runs only those.
- **B5 — the computer stalls** (about 2 minutes, no hands). One 8 s motion as a replay and as a stream, without a stall and
  with three of 100, 250 and 500 ms. Bars: no latch; every joint within its fixed limit of the goal, also without a stall;
  the replay's error with stalls at most 1.5 times the one without; in a stream every goal is its row's, the arm rests
  during the stall without swinging back (3 ticks) and is judged from 1.2 s after it (owner,
  D-20261223-bench-bars-cycle-and-stream). The stream's error over the whole run is recorded and shown, not judged: its
  lost rows are a way the arm has to catch up.
- **B10 — the end of the position map** (about 3 minutes). You turn the limp joint 2, then 3, by hand to its +180° stop and
  support it there, and type `refuse` with your hands away: the torque-on must be refused, as today's driver refuses it. Then
  joint 3 unfolds to its full extension
  (the goal is clamped at tick 3967) and runs into that clamp at 1, 2 and 4.36 rad/s without slowing down — **the last is
  the servos' full speed: stand back, hand at the 12 V switch** (it asks before each). Bar: under 128 ticks past the goal. If a
  joint's stop lies before tick 4056 the case is `not done`: the stop itself then protects the edge. A stop that lets the
  joint past the END of its map is another matter: the program says by how many degrees. Up to 3.5 the torque-on is
  still refused; further on neither the board nor today's driver refuses it and the joint would turn half a turn, so the
  case fails without trying it. **That is a finding about the arm, not the board: tell the build session the degrees.**
- **HIL — the checklist** (about 45 minutes, 5 of them the idle rule). It says what to do with your hands: the RESET and the
  BOOT key, a servo cable, the 12 V, esptool, and a shop servo in servo 6's place (it needs the number 6:
  `spare_number.py`). In
  `one-joint-at-a-time` you say which joint moved and which way: **look, do not guess**, nothing else finds two joints that
  are mixed up in the board's whole view. **`servos-asked-directly` can be done only before SW1 is glued** (an assembled
  kit has it glued): a second USB cable goes into the HAT's servo socket (`--servo-port`). The arm glides to a pose and
  goes limp, a hand under the forearm; lay it down so that it rests by itself, and then you have both hands for SW1: over
  to the set-up position, Enter, and back when it asks. Leave the arm alone meanwhile. If the program ends in between, put SW1
  back; the arm is limp. It also reads each servo's `torque_limit` (register 48: 150 at the claw, 800 elsewhere): the only look
  at whether a servo really takes its stored limit when its power comes, on which the claw's force after a servo swap rests. That moving SW1 with the 12 V on harms nothing is assumed, not measured. Do `idle-across-restart`
  twice, cold and warm: it also measures the board's oscillator. `--items
  boot-key-glide,brown-out` runs only those; `--help` lists them. When the board noticed nothing it asks whether you did it:
  answer honestly, `n` is „not done“, `y` is a failure of the board. Three items are about updates and the provisioning gate:
  `dfu-signature` (`--image native/bench/images/prod/edubotics_hat_a.bin`, the unsigned image this board runs), `prov-nonces`
  (19 restarts) and `passthrough-idle`, for which the owner's provisioning key must be there (`--authority-key
  <its path on the medium>`; openssl asks for the passphrase, nothing of ours reads the key).
- **P7 — the power cut in an update** (sitting 6; about 100 minutes by hand, 40 with a relay). The board runs the image `p7`, a `bench`
  image with a key of its own; its 60 signed updates and 5 that fail their self-test lie beside it (`images/p7/updates`). `images.sh p7`
  makes all of that at once and deletes the key, so a new folder comes with a new image: copy the whole of `images/p7`.

  ```bash
  python native/bench/p7_ota_power_cut.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
  ```

  **One supply: the USB cable in the HAT's ESP32 socket. The 12 V stays off the whole time, and no cable goes into the servo socket**: each of
  them would keep the board alive, and a cut would be none (the program notices, says so once, and counts no failure of the board).
  47 updates lose their power at a moment that is drawn: the program says NOW, you pull the USB cable, and plug it in again when it
  asks. **Never before it says so**, for an answer that stays away earlier is the board's fault; a cable that slipped
  is asked for again. `trials-cut-off` ends one good image on trial three times, `trials-restarted` does it with a restart and without your
  hands, and it must be taken afterwards all the same. `refused-images` and `failing-image` need no hands either. Each is a case, kept as soon as it is over: stop when you like, `sitting.py 6`
  goes on where it was. A relay does the pulling with `--off "<command>" --on "<command>"`. It fails when the board does not answer,
  runs an image nobody sent, restarts without a cut (it is asked for its reset reason after every one), takes an older image or a wrong
  signature, refuses the failing image before or after its third time, or answers a chunk later than the arm link waits (2 s). Should you
  read a panic text of the board's: the interrupt watchdog's always names CPU0, whichever core it was. The record holds the longest
  answer (`chunk_worst_ms`), the longest check of an image (`end_ms`) and, in the board's own clock, the longest time a flash operation
  stopped it (`longest_flash_operation_us`): **the first measurement of a real sector erase**. `proposed_values.py` says what follows for
  `CONFIG_ESP_TASK_WDT_TIMEOUT_S` and `END_DEADLINE_MS`; `dfu.py`'s bound rests on the datasheet's 400 ms until then. It needs no arm,
  only the HAT and its cable. A board that does not answer is not lost: the chip's own loader is in its ROM, and `flash_image.py p7` writes
  it over the same cable; but first the build session looks at what went wrong.

  **When it is due again:** when the update's own code changed or what it stands on (`hat_a/tools/update_ground.py` lists the files: the
  update, the start, the partition table, the settings, ESP-IDF's version), not with every new firmware. The record carries that
  fingerprint (`update_ground`), the sitting counts the cuts by it, and `pilot_gate.py` signs no firmware for a school whose fingerprint is another.

**The images for X1, X2, X4, X5, X8 and X10** are `bench` images; what is compiled into one is in its version, which every
program prints (`b1-bench-254t` = Acceleration 254, the tracker on). `<bench pub>` is the session's own public key, kept
outside the repository (`native/KEYS.md`); `--scratch-key` will do where nothing is updated over the wire:

```bash
native/firmware/hat_a/build.sh --variant bench --bench-key <bench pub> --acceleration 0      # then 50, 150, 254: X1
native/firmware/hat_a/build.sh --variant bench --bench-key <bench pub> --acceleration 254 --tracker   # X4 (E2), X5, X8
```

Each build overwrites `build/bench/`: copy the folder before the next (`images.sh` does it for all of them). The board offers those gates goal ramps up to
4.36 rad/s, steps from one tick, a new target in mid-motion and a hold at speed (`TRAJ`, `STOP`), goal, position, speed and
load of every cycle (STATE, the 10 s ring) and the cycle's own time (HEALTH `max_cycle_us`, X9). It alone also reads and sends every servo's current in every
cycle (`DIAG_CURRENTS`), 15 bytes a servo instead of 6: about half a millisecond a cycle more than the product's image, so X9 measures a little too much, never too
little. It does **not** read or
write the servos' registers 21–27, 37–39 and 84–86: put SW1 in the set-up position and use `b9_register_dump.py` on the
HAT's servo socket for that, before and after.

## 18. The motion gates, X1 to X10, and VR11

Their images carry their number in the version (`b1-bench-254t`: Acceleration 254, the tracker on); each program says so
when it runs on another. Each needs the arm's register dump (section 10), and X4, X5 and X6 need X2 before them. The pages
say the order.

| Program | Image | What comes out |
|---|---|---|
| `x1_planner.py` | 50, then 150, 0, 254 | Does the servo plan its way with `Acceleration`? It compares ramps of the same speed between the images; `--judge` says it again from the records. „a unit of its own“: it plans, but a count of `Acceleration` is worth another number than the vendor writes, and which one is said. „can not tell“ is an answer. |
| `x2_inner_loop.py` | 254 | The loop of each servo and the sag of each joint, in the simulator's own form, checked on a swing it has not seen (8 ticks). Only the lag, the sag and what is marked identified are measurements: stiffness, damping and feed-forward trade against each other. A joint the model does not explain is recorded and not judged; the others go on. All six servos have to carry the P 32 the arm ships with. |
| `x4_jumps.py` | 254, 254t | A stream that jumps and is let run out: no knock, no more than 1.3 times the bound's acceleration, at most 10 ticks past its rest. |
| `x5_stops.py` | 254, 254t | How far a joint goes on after a stop from 1, 2 and 3 rad/s, in degrees and in centimetres at the claw. **How many centimetres are all right you decide** when you have read them (D-20261224-stop-distance-after-the-bench); until then its best answer is `no_bar`. |
| `x6_stall_at_speed.py` | 254, 254t | The stream ends at full speed: a stall of 250 ms, a lost relay, a lost inference. |
| `x8_noise_heat.py` | 50, then 254 | Half an hour of the same motion: the sound level you type, the temperatures, and how often a servo gives no answer for 40 to 300 ms (a motion may end for it: `SILENT_GOAL_TICKS`). **It shows one motion in one room**: not a lesson's mix, not a hot day, not another table, not an arm that has run for a year. |
| `x9_cycle_time.py` | 254t | The board's longest cycle on a path and in both streams. A cycle in which a reply was lost is not judged. |
| `x10_dead_zone.py` | 50 | The smallest goal step that moves a joint (the smallest there is is one tick), and its hysteresis. |
| `vr11_joint4.py` | prod | Joint 4 at both ends: does anything touch? |

**What X5 and X6 do judge:** a joint that goes on for more than 1.3 times what this arm's own servo needs, by the planner X1
found, the loop X2 measured and gravity's pull where the arm stands; one that swings back by more than 10 ticks (a motor
weaker than the stop it is asked for: worth knowing); and a board that writes other goals than its rule gives, whatever the
servo makes of them.

**How heavy the arm is for its own shoulder** decides which of these gates, holds and falls it does, and not the scale: the scale has the base in
it. `shoulder_load.py` (sitting 2, after the first glide) brings the arm to the pose „stretched“ from above and from below, three times
each, and reads the shoulder's load: the mean of the two is gravity's, half their difference is what the gears hold. The runner then asks of every step, along
its own paths, whether the shoulder stays within its rated torque on average and under the stop rule's line at its hardest; what is too much
for this arm is left out with the reason. Without that reading none of these steps runs. A low supply and a warm or weak servo make the arm
look heavier than it is: a step too many is left out then, never one too few. `vr_checks.py --manual C0` weighs the arm all the same: that number
corrects the drawing's masses.

**Was the bag on?** The grams in a record come from the command line. So the loads of joints 2 to 4 are read against it: they have to rise by half to 1.6
times what the bag makes them by the weight calculation, over the same pose with nothing on the claw. If they do not, the step is asked for again, and
no value rests on that hold. 20 g are too light to be told from the encoder's own steps and are not asked.

**A trial value in the servos** (register 21 for X2, register 85 for X1): `trial_registers.py set p16` writes the old values
to the disk first, then the trial value, which the 12 V switch also takes away. `trial_registers.py restore` puts the old
values back whatever happened, and lets go only after a power cycle has shown them. Until then every other program refuses
to start.

## 19. The leader's gates: V1-LAG, B13, X3, X12

They run through the product's own arm link, started as the app starts it. The leader keeps its own adapter and its own 6 V
supply (section 16). The follower comes to the leader before each part: hold the leader still until you read GO.
`x12_leader_noise.py` runs once with each of the relay's two clocks, and says beside it how late the leader's answers come on this
laptop (what the app's patience with a leader rests on); `b12_teleop_lag_v1.py` is judged against the OMX's lag
(section 13), so that has to be recorded first.

**What nobody has measured yet**: `python native/bench/unmeasured.py` lists every constant the firmware runs on that waits
for one of these gates. An entry goes when you have signed its record off.

## 20. B6 and X11 — the collision stop (`b6_collision.py`, `b6_fit.py`)

The board stops an arm **that stands on something**: when a servo at rest carries much more, or much less, than the arm's own weight explains (spec B, B16). For
that it must know this arm. **What it does not do:** it judges a joint only while that joint rests. An arm that is led, by the leader or by a program, does not
rest: the claw stands on the thing, the servos give way, and the joints fold on around it. Until the leader stops, only the servos' own torque limit holds the
force down, about 12 N at the claw at HOME by the vendor's numbers, more nearer the base. The step `touch` measures it.
**As long as it does not, its collision stop is not armed**: `COLLISION_FIT_RECORD` in `native/protocol/arm_spec.py` is `None`, every program that moves the
arm says so before it starts, and so does every page. Then only you stop the arm.

Before the first school gets this stop, a **second arm** goes through its load maps: sitting 8, about 3 h 35 min. Every arm gets the same numbers, and one that hangs
less than the measured one climbs after a stop. „evaluate“ prints how far, and ships the smaller hang of the two.

Sitting 7 (`python native/bench/sitting.py 7`) has the steps in their order and says what it waits for. Three times that is the build session:

| | Step | Needs | What it gives |
|---|---|---|---|
| 1 | `load-maps-0.3`, `-0.8`, `-1.6` | nothing but the first sittings; no weights, no fit | what each servo carries in 200 poses, at rest and moving |
| 2 | *the build session* | the scale (sitting 1, `weigh`) | the masses in the stop's model are this arm's. The drawing's are twice too heavy |
| 3 | `evaluate` | 1 and 2 | the first numbers: a block for `arm_spec.py` |
| 4 | *the build session* | 3 | new images with these numbers; sitting 3's checklist once more on them |
| 5 | `press`, `touch`, `lift`, `half-hour` | 4; for the half hour the leader | how hard it must be pressed; how hard it presses when it comes down by itself; whether the heaviest object a school lifts stops it; whether it ever stops for nothing |
| 6 | `evaluate-again` | 5 | the numbers that ship, for your signature |
| 7 | *the build session* | 6 | the images that ship |
| 8 | `lift` once more, `press-shipping`, `half-hour-shipping` | 7 | the weight with the numbers that ship; X11: the same two on what ships |

**What is done once and for all: the maps, 54 minutes.** They are true of the arm, whatever stop is reckoned from them, and hold every servo's current, too, so
that a later stop which also judges a moving arm needs no new ones. **What comes again when the build session changes how the stop decides:** steps 5 and 8, 71 and
56 minutes; they test one way of stopping, and what an arm does after a stop is in no record of another one. The presses, too, stay valid when only the numbers
change and new images are made from them. Neither is valid any more when a servo, the supply or a printed
part was changed (`sitting.py changed`), and B6 is repeated once a wrist camera is mounted (`--camera-mounted wrist:<model>`).

```
python native/bench/b6_collision.py maps --bench --port COM5 --arm-serial V1-0001
python native/bench/b6_fit.py --arm-serial V1-0001
python native/bench/b6_collision.py contact --bench --port COM5 --arm-serial V1-0001
python native/bench/b6_collision.py touch --bench --port COM5 --arm-serial V1-0001
python native/bench/b6_collision.py lift --bench --port COM5 --arm-serial V1-0001
python native/bench/b6_collision.py soak --bench --port COM5 --leader-port COM7 --arm-serial V1-0001
```

- **maps**: from HOME through five blocks of forty poses and back to HOME, at three speeds, a second in every pose. The poses are in `b6_poses.json`;
  `b6_poses.py` wrote them (seeded) and says what it asked of every glide: 30 mm above the table, clear of the arm itself, no joint above 40 % of its
  `Max_Torque_Limit` (a third more weight than calculated still stays under the shoulder's stop rule). A record for three blocks, kept after each of them; what is
  missing is asked for again, nothing else. A servo that protects itself ends the run: the arm stays where it is, and you take it. Nothing is judged here beyond
  that: what the loads mean is the evaluation's. The table holds the goals too: how far each servo hangs below its goal for what it carries. And the currents (one step is 6.5 mA by the
  vendor), which nothing uses yet.
- **`b6_fit.py`** takes all of this arm's own records by itself: the maps, the soaks (one with a false trip counts like the others: those cycles are the ones θ has to clear), the presses. It leaves out every cycle with a missed reply
  or a status bit. For each joint it fits a and d at rest (a only where gravity acts: joints 2 to 4), then b and c in motion; every fifth block of 500 cycles
  is held out and judged on its own. θ is 6 σ of what is left at rest, 100 at least, and a θ that does not clear the largest run of 15 cycles by 10 % fails.
  It replays its numbers on the board's own detector: never a trip where nothing touched the arm, a trip in every press. **It gives no block for `arm_spec.py`**
  while this arm has not been on the scale, while a servo's goal does not lie against what it carries, while a joint hangs farther than an image may be built with, while the model's moving links weigh more or less than any real arm's (0.6 to 1.0 kg), or while a block of the maps
  is missing: it says which. **At the end it says what other stops would have done with the same records** (`lib/other_stops.py`), reckoned only, nothing of it is
  armed: the allowance of an empty claw; the weight allowed only downwards, where a weight can pull, so that a hand under the claw would stop the arm at about a third
  of the force; and all joints together as one force at the claw. For each: how often it would have tripped with nothing touched and in the lifts, and how much
  earlier in every press. What it cannot say: how a tight one does while pupils carry things, because the half hour is run with an empty claw.
- **contact**: the arm holds HOME, its claw closed (open, its tips stand 14 cm apart); three points (the claw's tip, the forearm just before the wrist, the upper arm at its middle), three times each. It asks you
  to come near, says PRESS NOW, and you press slowly, from above or from the side, until it gives way; then you type the gauge's peak. 15 N at the claw's tip is
  the most, and 150 ms after the debounce. A stop that the board does not call armed is a failure, not a quiet pass. After a trip the arm holds at its reading
  and the hang its weight explains, so it neither presses on nor sinks: 3 cm at the claw is the most it may go. **An arm that carries something the model does not
  know still sinks, 2 cm with 100 g in the claw.** The record has how far it went (`sank_cm`) and what it pressed before and after
  (`pressed_before_and_after`). **It fails when the claw goes UP by more than 1 cm** (`climbs_cm`): then the board has another arm's numbers, or one was typed
  wrong. That is read from the arm once your hands are off it, because a hand that lets go late hides most of the rise.
- **touch**: the arm itself comes down. PF-1's gauge stands upright in its vise on the padded block, its head 13 to 15 cm above the table, 28 cm in front of the
  middle of the base, never held by hand. Joint 3 lowers the claw onto it at 0.1 rad/s, then at 0.3, then at 1, each only when the slower one stayed under 15 N,
  and goes on for a second and a half after the end of its way; you type the peak. The record says how long some joint had been beyond its threshold before
  the stop tripped (`looked_away_ms`): what a stop that also judges moving joints would have gained. What such a stop would need, `b6_fit.py` prints from the
  maps: the threshold each joint would have to have, by speed, not to trip with nothing touched.
- **lift**: a bag of 200 g taped to the claw (`COLLISION_PAYLOAD_G`), twelve poses at 0.5 rad/s, a second and a half in each. The stop does not know what the
  claw carries, so this is what its threshold was made wide enough for. It must not trip; the record says how much room was left (`room_left`). Another weight is
  that one constant, `python native/bench/b6_poses.py` for the poses, then the evaluation, the lift and the half hour again.
- **soak**: half an hour behind the leader. After a trip it asks whether something touched the arm. „y“: the half hour counts for nothing and ends. „n“: a false
  trip, it goes on after your word, and it counts against these numbers for good: no other half hour takes it back, only other numbers. It says „pass“ only when the board called its stop
  armed all the time and the arm came to rest at least twice a minute: it judges an arm that rests, and one that never does proves nothing.
- `--gate X11` names these runs X11's; `--program-scope` adds programs to what the stop guards.

**The list of trips** (`lib/trips.py`, records of their own named `TRIP-…`). Every time the board's stop trips, in whatever program, it is written down in that moment:
which joints, what the claw carried, the numbers the stop ran with; then what had touched the arm. Whether the stop ever took a sound arm for a collision is
answered from this list alone. You may lift again, or run another half hour with other numbers, but no entry goes away by it: the sentence you sign
(`proposed_values.py`, `COLLISION_THETA`) names every trip with nothing touching the arm, of every arm, with the threshold then and now.

X11 is more than these two: 180 legs of every moving arm motion (each joint is judged once it rests) in seven classes (program contact and transit legs, jog moves, replays, the two home glides, the
sync glide). The app itself drives them, so they wait for it; until they are done without a false trip the stop guards teleoperation alone.

## After the session

Commit the records under `native/bench/records/phase1/`. Tell the build session which
proposed bars
you approve, change or reject; it writes the sign-off files from your message, quoted verbatim.
