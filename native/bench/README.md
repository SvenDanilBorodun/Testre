# Bench runbook — native arm kit (spec B)

Bench-only tools for the owner. Nothing here is product code: the app never imports `native/bench`.
Every bar a script prints is a **proposal**; the owner approves or changes it at its gate, and the
approval is a sign-off file `native/bench/signoffs/<gate>-<n>.json` that the build session writes
only from an explicit owner message (appendix proofs §1.3). Records land in
`native/bench/records/phase1/<record_id>/` (`record.json` + `raw/*.csv.gz`); commit them.

## Safety, every session

- A hand near the 12 V switch. Nobody under or beside the arm's fall direction.
- The HAT is powered only through the XT60 with its inline fuse; its 5.5 × 2.5 mm jack and screw
  terminal stay empty (they are wired in parallel), its RS-485 terminal stays empty, and it is not
  mounted on a Raspberry Pi (main spec §6.2, the HAT's schematic).
- The arm is laid down at the end of every session.

## What you need

- A machine with Docker for the build (the pinned ESP-IDF image is pulled by digest the first time,
  about 13 GB).
- The bench PC (Windows 11): Python 3.12 or newer, then `python -m pip install pyserial esptool==5.6.0`
  (esptool 5.6.0 is the version in the pinned image).
- HAT (A) #1, the V1 follower on its bus, the 12 V supply.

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

## After the session

Commit the records under `native/bench/records/phase1/`. Tell the build session which proposed bars
you approve, change or reject; it writes the sign-off files from your message, quoted verbatim.
