# One kit: its follower arm, from loose servos to a glued switch

For each kit once, alone. You need no private key for this page. At the end one program says „… is whole“; until then the kit does not leave.

**On the table:** the HAT; six new servos for 12 V, two STS3250 and four STS3215 (read their labels); the printed parts, screws and the jig; the 12 V supply with the yellow plug and the
fuse in its line; two USB-C cables that carry data; glue, tape and a blanking plug for the round jack; the sticker with this kit's serial, here `V1-0002`.

**Two USB sockets look alike, and a cable in the wrong one looks like a dead board. It is none.** Both lie at the same edge of the HAT, with their names printed beside them;
`ESP32-USB` stands between the two and means the outer one, so go by the yellow plug:

| Name here | Printed on the HAT | What it reaches |
|---|---|---|
| **servo socket** | `Bus Servo`: the one next to the yellow plug | the servos, but only while SW1 stands at `USB` |
| **ESP32 socket** | `ESP32-USB`: the outer one, farther from the yellow plug | the board's own chip, wherever SW1 stands |
| **SW1** | the slide switch, `ESP32` at one end and `USB` at the other | who has the servos: this computer (`USB`) or the board (`ESP32`) |

Do you read something else on yours? Stop, and tell the build session.

Each socket has a COM number of its own (Device Manager, Ports). Write them down when you first see them: servo socket COM____, ESP32 socket COM____.
Below, COM6 stands for the servo socket and COM5 for the ESP32 socket.

**The line under each step** says how everything stands when you type its command. The programs speak German: `[OK]` is good, `[INFO]` needs nothing from you (also the one that
names SUPABASE), `[FEHLER]` says what to do. **Something this page does not name: 12 V off, stop, and send what the screen says to the build session.**

**Before the first kit, once.** Your two PUBLIC keys lie in `native/firmware/keys/` (`native/KEYS.md`), and after that `native/bench/images.sh prod` was run and
the folder `native/bench/images` copied to this computer. Without them a kit could never be updated: step 4 refuses such an image, and nothing is wrong with the
board then. (Your own bench arm may run it: flash it without `--kit`, and do not glue it.) On this computer: Python 3.12 and
`python -m pip install pyserial esptool==5.6.0`. Every command is typed in the repository's folder.

**Always.** The 12 V go into the yellow plug, with the fuse in the line, and nowhere else: the round jack, the green screws and the white RS485 plug stay empty. The HAT sits
on no Raspberry Pi. Plugs and SW1 move only while the 12 V are off. No other board, adapter or leader hangs on this computer.

## 1. Each servo gets its number, before the arm is screwed together

12 V: on · USB cable: servo socket · SW1: USB

New servos all have number 1. One STS3215 keeps it: that is joint 1. The other five get theirs one after the other, each ALONE in one of the HAT's two white servo plugs, with the
12 V off while you change it. The STS3250 become 2 and 3, the STS3215 become 4, 5 and 6 (6 is the claw):

```
python tools/feetech_provision.py assign-id --port COM6 --from 1 --to 2
python tools/feetech_provision.py assign-id --port COM6 --from 1 --to 3
python tools/feetech_provision.py assign-id --port COM6 --from 1 --to 4
python tools/feetech_provision.py assign-id --port COM6 --from 1 --to 5
python tools/feetech_provision.py assign-id --port COM6 --from 1 --to 6
```

You should see `[OK] Der Servo mit der ID 1 hat jetzt die ID 2.`, then 3, and so on. Write its number on each servo at once.

## 2. The arm goes into the jig

12 V: off · USB cable: servo socket · SW1: USB

Screw the arm together, each servo in the joint of its number, and the arm's servo cable into a white servo plug of the HAT. Folded flat into the jig, every joint at its stop in the
jig, the claw closed. It stays there until step 3 is over: what step 3 stores is where the arm stands in that moment.

## 3. The servos learn where they stand and what they may do

12 V: on · USB cable: servo socket · SW1: USB

```
python tools/feetech_provision.py --arm v1 --port COM6 --serial V1-0002
```

The serial is the one on this kit's sticker. You should see `[OK] Provisionierung abgeschlossen`. This arm's record is now `tools/v1_records/V1-0002.json`: keep it.

After any `[FEHLER]`: leave the arm in the jig, do what the line says, type the same command again.

`[WARNUNG] Servo 2 ist ein STS3215`: two servos have each other's number. Take both out, give each the right one as in step 1 (`--from` the number it has now), and do steps 2 and 3 again.

„Servo 1 antwortet nicht“ is hardly ever a broken servo: 12 V on? The cable in the servo socket (next to the yellow plug)? SW1 at `USB`?

## 4. The board gets its firmware

12 V: off · USB cable: ESP32 socket · SW1: USB

The cable moves to the other socket. SW1 stays: what the shop left on the chip must not reach the servos.

```
python native/bench/flash_image.py prod --port COM5 --erase --kit
```

It writes the build that `native/bench/images/prod/BUILD-MANIFEST.json` names, with esptool. You should see `b…-prod runs on the board`. If esptool finds no chip: is the cable in
the ESP32 socket (the outer one)? SW1 does not matter here. Then hold BOOT, tap EN, let BOOT go, and once more.

**Once a pilot firmware is released** (`native/firmware/releases/<n>/SIGNED-MANIFEST.json` is there) a kit gets that very file: check out the commit it names, build `prod`
there, do this step with it, and put the released file over it:
`python -m esptool --chip esp32 --port COM5 write-flash 0x20000 edubotics-hat_a-prod-b<n>.bin`

## 5. SW1 goes over, and the board looks at its arm

12 V: on · USB cable: both sockets · SW1: ESP32

12 V off, SW1 to `ESP32`, all the way. A second USB cable into the servo socket, so that this computer sees that it is silent now. Then 12 V on.

```
python native/bench/vr_checks.py --bench --kit --arm-serial V1-0002
```

You should see `V1-0002 is whole`. `NOT YET: …` names the one thing that is left; do it and type the command again.

## 6. The glue

12 V: off · USB cable: none · SW1: ESP32

Every plug out. A drop of glue on the slider of SW1, at `ESP32`, none into its slot. Let it dry.

## 7. The same look again, after the glue

12 V: on · USB cable: both sockets · SW1: ESP32

```
python native/bench/vr_checks.py --bench --kit --arm-serial V1-0002
```

`V1-0002 is whole` again: the kit is done. 12 V off, every plug out, tape over the servo socket and a blanking plug into the round jack: in school nothing belongs
there. Send two things to the build session: the folder `native/bench/records` (it names the firmware's number, and every later firmware must have a higher one) and the arm's
record from step 3, `tools/v1_records/V1-0002.json`.

---

# Later: one servo of a finished kit is swapped

This one needs **your provisioning key** on its medium, and `openssl version` must answer in the window you type in. SW1 stays glued: the way to the servos leads through the board.

1. The new servo gets the old one's number first, alone on the plain Bus Servo Adapter with 12 V: `python tools/feetech_provision.py assign-id --port COM7 --from 1 --to 4`
   (a new servo for joint 1 keeps the 1 it has: no command). The same type as the old one (step 1 above), for 12 V. Never a leader's servo.
2. 12 V off, the servo into the arm, the whole arm into the jig (step 2 above): all six are stored anew.
3. One USB cable into the **ESP32 socket** (the outer one, `ESP32-USB`). The app closed. 12 V on. The arm must be limp.
4. The medium in, then:

   ```
   python tools/feetech_provision.py --arm v1 --transport board --port COM5 --serial V1-0002 --authority-key E:\provision_authority.pem
   ```

   openssl asks for the passphrase; you have one minute.

   One more question comes only if the arm is not in its jig: `[WARNUNG] Schon eingerichtet und neben der Nullstellung: Servo 2 um 40°`. Press Enter (nothing was written), lay the
   arm in properly, the same command again. Only if you took that very joint apart and the arm lies right: `weiter`.
5. After the last `[OK]`: 12 V off and on, once. The medium out. Send the arm's new record, `tools/v1_records/V1-0002.json`, to the build session.
6. Start the app: it finds the arm. In Roboter Studio the arm check once more, for the joints have new zeros.

It broke off, or the window was closed? Leave the arm in the jig and type the command again, at once if you like. If you stop there instead: the board comes back by itself after ten
minutes, and the arm stays limp all the while.
