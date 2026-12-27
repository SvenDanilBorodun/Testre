# 2026-12-25 — A servo is swapped through the board, and one page sets up a kit (spec B's B11, the board half)

The leader's half was built on 22 December; this is what B10's passthrough was made for. `tools/feetech_provision.py`
takes `--transport board --authority-key PATH` for one servo swapped on a kit whose SW1 is glued, `native/bench/KIT-ASSEMBLY.md`
is the page by which a kit is set up, `vr_checks.py --kit` its last check. The tool's follower stream over the adapter did
not change by one byte (`fixtures/provision_follower_stream.json`, untouched), and through the board the servos hear the
same packets after one look at the jig.

What the build found, that the rules now say:

- **The two USB sockets and the switch have names printed on the HAT**, and nothing of ours used them: `Bus Servo` next to the
  yellow plug, `ESP32-USB` farther from it, SW1 between `ESP32` and `USB`, the keys `EN` and `BOOT` (the maker's product photo; the spec had
  read only the wiki and says that none is named). On the same day a cable in the wrong socket had been taken for a dead board. The print alone leads astray too: both sockets lie at one edge, and `ESP32-USB` stands exactly between them (the
  first version of the page said „at the board's edge“). So every text says the place by the yellow plug as well.
- **The spec said that a kit needs no key. It needs the two public ones**: until they are committed `images.sh` builds `prod` with a
  scratch key whose private half nobody has. A kit flashed with that would never take an update, and nobody would notice before the
  first one. The page's flash step and the last check refuse such an image, and say that nothing is wrong with the board.
- **A board's word on its servos is as old as its start.** The first version of `--kit` said „whole“ of a kit whose 12 V were off: the board
  lives on its USB cable, had found six good servos at its start, and probes again only while something is wrong. The check restarts it first.
- **The 12 V alone do not restart the board either**, for the same reason; but they are what the new servo needs: it takes its torque limit
  into RAM at power-on, and a new claw would press with the factory's 1000 instead of 150 until then. The tool's last line asks for it. Asking was
  not enough: whoever started the app first had a claw with 1000 under power (the independent check, 27 December). `assign-id` stores the
  joint's limit with the number now, and a numbered servo is unplugged before it goes into the arm. We had written that only the firmware could do it.
- **An arm beside its jig spoiled five good zeros in silence**: joint 2 forty degrees off ended in `[OK]`. Over the board the tool reads the servos that
  were set up before, before its first write, and asks when one is not at its zero. The first cure took the board's own readings, which it sends
  before the passphrase and which cost no packet: it named nobody when the arm had been moved a moment ago. Beside a new servo, which answers
  late, the board misses another one in every cycle and goes on telling its position from the start (a new servo 1 hides joint 2, a new 4 the claw).
- Over the board a lost USB cable read as „Servo 1 antwortet nicht“: the client raised the servo's error for its own silence. It has a code
  of its own now.
- A servo that fell silent in the middle, a port that was not there and a Ctrl+C ended in a Python traceback, over the adapter too. All three
  are sentences now, since the page is followed by one person alone.
- The page had the day's trap in its own first step: `assign-id` with the cable in the wrong socket said only that no servo answers, and a wrong
  COM number was a traceback. Every step's wrong sockets are tried now, and each ends in the sentence that names the right one.
- No pilot firmware is signed any more that a recorded kit would refuse for its number (`fwsign.py::newest_kit`).
